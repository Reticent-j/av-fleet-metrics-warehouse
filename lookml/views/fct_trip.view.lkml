view: fct_trip {
  sql_table_name: marts.fct_trip ;;

  dimension: trip_id {
    primary_key: yes
    type: string
    sql: ${TABLE}.trip_id ;;
  }

  dimension: vehicle_id {
    hidden: yes
    type: string
    sql: ${TABLE}.vehicle_id ;;
  }

  dimension: depot_id {
    hidden: yes
    type: string
    sql: ${TABLE}.depot_id ;;
  }

  dimension: release_id {
    hidden: yes
    type: string
    sql: ${TABLE}.release_id ;;
  }

  dimension: date_day {
    hidden: yes
    type: date
    sql: ${TABLE}.date_day ;;
  }

  dimension_group: started {
    type: time
    timeframes: [raw, time, hour_of_day, date, week, month]
    sql: ${TABLE}.started_at ;;
  }

  dimension: duration_min {
    type: number
    sql: ${TABLE}.duration_min ;;
    value_format_name: decimal_1
  }

  dimension: distance_mi {
    type: number
    sql: ${TABLE}.distance_mi ;;
  }

  dimension: autonomous_mi {
    type: number
    sql: ${TABLE}.autonomous_mi ;;
  }

  dimension: weather {
    type: string
    sql: ${TABLE}.weather ;;
  }

  dimension: time_of_day {
    type: string
    sql: ${TABLE}.time_of_day ;;
    order_by_field: time_of_day_order
  }

  dimension: time_of_day_order {
    hidden: yes
    type: number
    sql: CASE ${TABLE}.time_of_day WHEN 'day' THEN 1 WHEN 'dusk' THEN 2 ELSE 3 END ;;
  }

  dimension: status {
    type: string
    sql: ${TABLE}.status ;;
  }

  measure: trip_count {
    type: count
    drill_fields: [trip_id, vehicle_id, started_time, weather, time_of_day, status]
  }

  measure: completed_trips {
    type: count
    filters: [status: "completed"]
  }

  measure: completion_rate {
    type: number
    sql: 1.0 * ${completed_trips} / NULLIF(${trip_count}, 0) ;;
    value_format_name: percent_2
  }

  measure: total_autonomous_miles {
    type: sum
    sql: ${autonomous_mi} ;;
    value_format_name: decimal_0
  }

  measure: total_miles {
    type: sum
    sql: ${distance_mi} ;;
    value_format_name: decimal_0
  }

  measure: autonomy_share {
    type: number
    sql: ${total_autonomous_miles} / NULLIF(${total_miles}, 0) ;;
    value_format_name: percent_1
  }
}
