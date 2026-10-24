pipeline {
    agent any

    options {
        buildDiscarder(logRotator(numToKeepStr: "30"))
        timeout(time: 30, unit: "MINUTES")
        disableConcurrentBuilds()
    }

    parameters {
        booleanParam(
            name: "FORCE_IMPORT",
            defaultValue: false,
            description: "Ignore le garde-fou de fréquence (6 h) et force la réimportation."
        )
        string(
            name: "FUEL_BACKFILL",
            defaultValue: "",
            description: "Années d'archives carburants à charger (ex. 2024,2025,2026). Vide en routine."
        )
    }

    triggers {
        cron("H 7 * * *")
    }

    environment {
        PGHOST     = "localhost"
        PGPORT     = "5432"
        PGDATABASE = "energy_db"
        PGUSER     = "energy"
        PGPASSWORD = credentials("pg-password-energy")

        ENERGY_SCHEMA = "energy"
        ENERGY_MIN_IMPORT_INTERVAL_HOURS = "6"
        ENERGY_POWER_DAYS = "7"
        ENERGY_COMMODITY_YEARS = "5"
        ENERGY_EQUITY_YEARS = "5"

        MAX_FUEL_AGE_DAYS = "5"
        MAX_FUEL_OIL_AGE_DAYS = "10"
        MAX_MARKET_AGE_DAYS = "7"
        MAX_POWER_AGE_DAYS = "2"
        MAX_IMPORT_AGE_HOURS = "36"

        TZ = "Europe/Paris"
    }

    stages {
        stage("Setup Python") {
            steps {
                sh """
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install --upgrade pip
                    pip install -r requirements.txt -r requirements-dev.txt
                """
            }
        }

        stage("Tests") {
            steps {
                sh """
                    . .venv/bin/activate
                    python -m pytest -q tests
                """
            }
        }

        stage("ETL") {
            environment {
                // Passe les paramètres par l'environnement : le script sh est
                // entre quotes simples, donc Groovy n'interprète aucun $VAR.
                ETL_FUEL_BACKFILL = "${params.FUEL_BACKFILL}"
                ETL_FORCE_IMPORT  = "${params.FORCE_IMPORT}"
            }
            steps {
                sh '''
                    . .venv/bin/activate
                    set --
                    if [ -n "$ETL_FUEL_BACKFILL" ]; then
                        set -- "$@" --fuel-backfill "$ETL_FUEL_BACKFILL"
                    fi
                    if [ "$ETL_FORCE_IMPORT" = "true" ]; then
                        set -- "$@" --force
                    fi
                    python -m energy_fr_tracker.etl "$@"
                '''
            }
        }

        stage("Fraîcheur") {
            steps {
                sh '''
                    . .venv/bin/activate
                    python scripts/verify_freshness.py
                '''
            }
        }
    }

    post {
        always {
            cleanWs(cleanWhenNotBuilt: false, deleteDirs: true)
        }
        success {
            echo "✅ Marché de l'énergie mis à jour."
        }
        unstable {
            echo "⚠️ Import partiel : certaines sources ont échoué, les autres sont à jour."
        }
        failure {
            echo "❌ Échec : consulter les logs (réseau, credentials PostgreSQL, schéma energy)."
        }
    }
}
