# ./setup fetches and builds mGBA once; after that, make is enough.
MGBA := third_party/mgba-src
BREW := $(shell brew --prefix)
CMAKE ?= .venv/bin/cmake
MG := -I$(MGBA)/include -Ibuild/mgba/include -I$(BREW)/include $(shell cat tools/mgba.defs)
LIBS := build/mgba/libmgba.a -L$(BREW)/lib -lSDL2 -lpng -lz -framework Foundation -framework CoreFoundation -framework OpenGL
.DELETE_ON_ERROR:
gba-cast: src/host.c build/gba.o build/enc.o build/page.h build/shell.h
	clang -O2 -Wall -Ibuild $(MG) -o build/gba-cast.new src/host.c build/gba.o build/enc.o $(LIBS)
	mv build/gba-cast.new $@   # replaced in one step, so a running copy is not disturbed
build/gba.o: src/gba.c src/gba.h src/enc.h build/rom.h build/mgba/libmgba.a ; clang -O2 -Wall -Wno-parentheses -Ibuild $(MG) -c -o $@ src/gba.c
build/enc.o: src/enc.c src/enc.h ; @mkdir -p build; clang -O3 -mcpu=native -Wall $(ENC) -c -o $@ src/enc.c
build/rom.h: rom/gba-cast.gba ; @mkdir -p build; (cd rom && xxd -i -n rom_gba gba-cast.gba) > $@
build/page.h: src/page.html ; @mkdir -p build; (cd src && xxd -i page.html) > $@
build/shell.h: assets/shell.webp ; @mkdir -p build; (cd assets && xxd -i shell.webp) > $@
build/mgba/libmgba.a:
	$(CMAKE) -S $(MGBA) -B build/mgba $(shell cat tools/mgba.flags) -DCMAKE_PREFIX_PATH=$(BREW) > build/mgba.log && $(CMAKE) --build build/mgba -j 8 >> build/mgba.log 2>&1

# The ROM is kept built, so this is only for changing it: brew install arm-none-eabi-gcc
rom: src/rom.c src/rom.ld
	arm-none-eabi-gcc -mcpu=arm7tdmi -O2 -Wall -ffreestanding -nostdlib -Wl,--no-warn-rwx-segments -T src/rom.ld -o build/rom.elf src/rom.c
	arm-none-eabi-objcopy -O binary build/rom.elf rom/gba-cast.gba
	printf '\226' | dd of=rom/gba-cast.gba bs=1 seek=178 conv=notrunc 2>/dev/null

# Every picture on the GBA's screen against what the encoder meant, on a made-up film; needs ffmpeg.
test: gba-cast
	ffmpeg -v error -y -f lavfi -i testsrc2=s=240x160:r=30:d=8 -f rawvideo -pix_fmt rgb24 build/test.rgb
	./gba-cast --test build/test.rgb --tone 1000
	./gba-cast --speed 4 --test build/test.rgb --tone 1000
# The browser version, into web/. Needs Emscripten in third_party/emsdk (see README) and cmake. web/ is kept built, so this is only for changing it.
EM := third_party/emsdk/upstream/emscripten
WEBDEF = $(shell sed -n 's/^C_DEFINES = //p' build/mgba-web/CMakeFiles/mgba.dir/flags.make)
web: build/mgba-web/libmgba.a build/rom.h
	$(EM)/emcc -O3 -msimd128 -D_GNU_SOURCE -Wall -Wno-parentheses -Ibuild -I$(MGBA)/include -Ibuild/mgba-web/include $(WEBDEF) src/web.c src/gba.c src/enc.c build/mgba-web/libmgba.a -o web/gba.mjs \
	  -sMODULARIZE -sEXPORT_ES6 -sENVIRONMENT=worker,node -sINITIAL_MEMORY=64MB -sSTACK_SIZE=1MB -sFILESYSTEM=0 -sEXPORTED_RUNTIME_METHODS=HEAPU8,HEAP16
build/mgba-web/libmgba.a: tools/mgba-web.flags
	$(EM)/emcmake $(CMAKE) -S $(MGBA) -B build/mgba-web $(shell cat tools/mgba-web.flags) "-DCMAKE_C_FLAGS=-msimd128 -D_GNU_SOURCE" > build/mgba-web.log 2>&1 && $(CMAKE) --build build/mgba-web -j 8 >> build/mgba-web.log 2>&1
web-test: ; node tools/web-test.mjs build/test.rgb
clean: ; rm -f build/*.o build/*.h build/test.rgb gba-cast
.PHONY: rom test web web-test clean
