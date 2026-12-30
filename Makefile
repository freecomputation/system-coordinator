.PHONY: check demo benchmark

PYTHON ?= python3

check:
	$(PYTHON) -B -m unittest discover -v
	$(PYTHON) -B system-coordinator --help >/dev/null
	$(PYTHON) -B queen --help >/dev/null

demo:
	$(PYTHON) -B system-coordinator replay < examples/trial.jsonl

benchmark:
	$(PYTHON) -B benchmark.py
