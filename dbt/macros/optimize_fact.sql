{# Optional Delta maintenance for the brief's extension: dbt run-operation optimize_fact #}
{% macro optimize_fact() %}
  {% do run_query("OPTIMIZE " ~ ref('fact_sales') ~ " ZORDER BY (product_key, store_key)") %}
  {% do log("OPTIMIZE + ZORDER done on fact_sales", info=True) %}
{% endmacro %}
