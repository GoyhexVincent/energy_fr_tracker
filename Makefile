DB_NAME ?= energy_db

.PHONY: db-bootstrap grafana-role grafana-install grafana-check \
        etl backfill verify test dashboard

db-bootstrap:
	bash scripts/bootstrap_energy_db.sh $(DB_NAME)

grafana-role:
	bash scripts/bootstrap_grafana.sh $(DB_NAME)

grafana-install:
	sudo bash scripts/install_grafana_provisioning.sh

grafana-check:
	curl -fsS http://127.0.0.1:3000/api/health
	@echo
	curl -fsS -u admin:$(ADMIN_PASSWORD) \
		http://127.0.0.1:3000/api/datasources/uid/energy-postgresql/health
	@echo

etl:
	python -m energy_fr_tracker.etl

backfill:
	python -m energy_fr_tracker.etl --fuel-backfill 2024,2025,2026 --force

verify:
	python scripts/verify_freshness.py

test:
	python -m pytest -q

dashboard:
	python scripts/build_dashboard.py
