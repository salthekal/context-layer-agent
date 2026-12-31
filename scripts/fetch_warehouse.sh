#!/usr/bin/env bash
# Downloads the public Cal-ITP warehouse at a fixed version and parses it with dbt (no database needed).
set -euo pipefail
COMMIT=1a088c4e1ae92054d66100333b8965727f82a64c
mkdir -p work && cd work
[ -d data-infra ] || git clone --filter=blob:none https://github.com/cal-itp/data-infra.git
cd data-infra && git checkout -q "$COMMIT" && cd warehouse && mkdir -p dbt_packages && cd dbt_packages
[ -d dbt_utils ] || git clone -q --depth 1 -b 1.3.3 https://github.com/dbt-labs/dbt-utils.git dbt_utils
[ -d dbt_expectations ] || git clone -q --depth 1 -b 0.10.10 https://github.com/metaplane/dbt-expectations.git dbt_expectations
[ -d dbt_date ] || git clone -q --depth 1 https://github.com/godatadriven/dbt-date.git dbt_date
rm -rf ./*/integration_tests && cd ..
DBT_SEND_ANONYMOUS_USAGE_STATS=false dbt parse --profiles-dir . --target prod
echo "Done: work/data-infra/warehouse/target/manifest.json"
