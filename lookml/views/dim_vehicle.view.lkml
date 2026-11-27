view: dim_vehicle {
  sql_table_name: marts.dim_vehicle ;;

  dimension: vehicle_id {
    primary_key: yes
    type: string
    sql: ${TABLE}.vehicle_id ;;
  }

  dimension: hardware_gen {
    label: "Hardware Generation"
    type: string
    sql: ${TABLE}.hardware_gen ;;
  }

  dimension: commissioned_on {
    type: date
    sql: ${TABLE}.commissioned_on ;;
  }

  measure: vehicle_count {
    type: count_distinct
    sql: ${vehicle_id} ;;
  }
}
