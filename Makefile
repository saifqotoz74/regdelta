.PHONY: seed serve test screenshots

seed:
	python3 -m regdelta seed

serve:
	python3 -m regdelta serve --port 8000

test:
	python3 -m pytest -q

screenshots:
	python3 scripts/screenshots.py 8000
