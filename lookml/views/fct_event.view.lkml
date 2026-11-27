view: fct_event {
  sql_table_name: marts.fct_event ;;

  dimension: event_id {
    primary_key: yes
    type: string
    sql: ${TABLE}.event_id ;;
  }

  dimension: trip_id {
    hidden: yes
    type: string
    sql: ${TABLE}.trip_id ;;
  }

  dimension: event_type {
    type: string
    sql: ${TABLE}.event_type ;;
  }

  dimension: is_safety_critical {
    type: yesno
    sql: ${TABLE}.is_safety_critical ;;
  }

  dimension_group: occurred {
    type: time
    timeframes: [raw, time, date, week, month]
    sql: ${TABLE}.occurred_at ;;
  }

  dimension: trip_mile {
    type: number
    sql: ${TABLE}.trip_mile ;;
  }

  measure: event_count {
    type: count
    drill_fields: [event_id, event_type, occurred_time, trip_mile]
  }

  measure: safety_disengagements {
    type: count
    filters: [event_type: "safety_disengagement"]
  }

  measure: nonsafety_disengagements {
    type: count
    filters: [event_type: "nonsafety_disengagement"]
  }

  measure: remote_assists {
    type: count
    filters: [event_type: "remote_assist"]
  }

  measure: hard_brakes {
    type: count
    filters: [event_type: "hard_brake"]
  }

  # Rate measures reference trip exposure, so they are valid only in explores that join
  # fct_event to fct_trip (fleet.model.lkml: explore fct_trip).
  measure: safety_disengagements_per_1k_mi {
    description: "Primary safety KPI. Pair with an exact Poisson interval before acting on it."
    type: number
    sql: 1000.0 * ${safety_disengagements} / NULLIF(${fct_trip.total_autonomous_miles}, 0) ;;
    value_format_name: decimal_2
  }

  measure: miles_per_safety_disengagement {
    type: number
    sql: ${fct_trip.total_autonomous_miles} / NULLIF(${safety_disengagements}, 0) ;;
    value_format_name: decimal_0
  }

  measure: interventions_per_1k_mi {
    description: "Vehicle-health metric: disengagements of either kind plus remote assists."
    type: number
    sql: 1000.0 * (${safety_disengagements} + ${nonsafety_disengagements} + ${remote_assists})
      / NULLIF(${fct_trip.total_autonomous_miles}, 0) ;;
    value_format_name: decimal_2
  }
}
