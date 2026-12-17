.PHONY: install test bench report demo serve
install: ; pip install -r requirements.txt
test: ; pytest -q
bench: ; python scripts/run_benchmark.py --seeds 20
report: ; python scripts/generate_report.py
demo: ; python scripts/run_demo.py
serve: ; uvicorn shadowops.api.app:app --reload
