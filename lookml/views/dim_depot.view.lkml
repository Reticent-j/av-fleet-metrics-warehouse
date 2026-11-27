view: dim_depot {
  sql_table_name: marts.dim_depot ;;

  dimension: depot_id {
    primary_key: yes
    type: string
    sql: ${TABLE}.depot_id ;;
  }

  dimension: city {
    type: string
    sql: ${TABLE}.city ;;
  }

  dimension: state {
    type: string
    map_layer_name: us_states
    sql: ${TABLE}.state ;;
  }

  dimension: opened_on {
    type: date
    sql: ${TABLE}.opened_on ;;
  }
}
