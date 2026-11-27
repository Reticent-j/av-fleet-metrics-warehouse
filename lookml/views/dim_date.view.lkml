view: dim_date {
  sql_table_name: marts.dim_date ;;

  dimension: date_day {
    primary_key: yes
    type: date
    sql: ${TABLE}.date_day ;;
  }

  dimension: week_start {
    type: date
    sql: ${TABLE}.week_start ;;
  }

  dimension: month_start {
    type: date
    sql: ${TABLE}.month_start ;;
  }

  dimension: iso_week {
    type: number
    sql: ${TABLE}.iso_week ;;
  }

  dimension: is_weekend {
    type: yesno
    sql: ${TABLE}.is_weekend ;;
  }
}
