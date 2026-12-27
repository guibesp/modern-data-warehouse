FROM apache/airflow:slim-3.4.1-python3.12

# dbt gets its own environment: its dependency tree conflicts with Airflow's constraints.
RUN python -m venv /opt/airflow/dbt-venv \
    && /opt/airflow/dbt-venv/bin/pip install --no-cache-dir "dbt-core==1.12.8" "dbt-postgres==1.11.0" \
    && ln -s /opt/airflow/dbt-venv/bin/dbt /home/airflow/.local/bin/dbt

RUN pip install --no-cache-dir \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt" \
    "apache-airflow==3.4.1" "apache-airflow-providers-standard" "apache-airflow-providers-fab" \
    asyncpg psycopg2-binary "psycopg[binary]" httpx pyyaml

WORKDIR /opt/mdw
COPY --chown=airflow:0 pyproject.toml ./
COPY --chown=airflow:0 src ./src
RUN pip install --no-cache-dir --no-deps .

COPY --chown=airflow:0 contracts ./contracts
COPY --chown=airflow:0 dbt ./dbt
COPY --chown=airflow:0 publication ./publication
COPY --chown=airflow:0 dags /opt/airflow/dags

ENV MDW_PROJECT_DIR=/opt/mdw \
    DBT_PROFILES_DIR=/opt/mdw/dbt
