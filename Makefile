CC = cc
CFLAGS = -std=c11 -Wall -Wextra
INC = -Ifirmware/lib/control -Ifirmware/lib/protocol

.PHONY: test py-test sim schematics diagrams

test: build/test_control build/test_protocol
	./build/test_control
	./build/test_protocol

py-test:
	PYTHONPATH=plant$${PYTHONPATH:+:$$PYTHONPATH} python -m unittest discover -s plant/tests -v

sim:
	./scripts/run-sim.sh

schematics:
	./docs/schematics/render.sh

diagrams:
	./docs/diagrams/render.sh

build/test_control: firmware/test/test_control.c firmware/lib/control/control.c
	@mkdir -p build
	$(CC) $(CFLAGS) $(INC) $^ -o $@

build/test_protocol: firmware/test/test_protocol.c firmware/lib/protocol/protocol.c
	@mkdir -p build
	$(CC) $(CFLAGS) $(INC) $^ -o $@ -lm
