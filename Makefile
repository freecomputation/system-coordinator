.PHONY: check demo benchmark

PYTHON ?= python3

check:
	$(PYTHON) -B -m unittest discover -v

demo:
	$(PYTHON) -B queen replay < examples/trial.jsonl

benchmark:
	$(PYTHON) -B benchmark.py
