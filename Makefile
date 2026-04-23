PYTHON ?= python3

.PHONY: report simulate-example verify test

report:
	$(PYTHON) scripts/build_forum_report.py

simulate-example:
	$(PYTHON) scripts/simulate_custom_irm.py --s2 0.32 --u-opt 0.87

verify:
	$(PYTHON) scripts/verify_reproducibility.py

test:
	$(PYTHON) -m unittest discover -s tests -p "test_*.py" -v
