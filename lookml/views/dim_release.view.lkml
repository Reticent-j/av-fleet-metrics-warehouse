view: dim_release {
  sql_table_name: marts.dim_release ;;

  dimension: release_id {
    primary_key: yes
    type: string
    sql: ${TABLE}.release_id ;;
    order_by_field: release_seq
  }

  dimension: release_seq {
    hidden: yes
    type: number
    sql: ${TABLE}.release_seq ;;
  }

  dimension: released_on {
    type: date
    sql: ${TABLE}.released_on ;;
  }

  dimension: previous_release_id {
    type: string
    sql: ${TABLE}.previous_release_id ;;
  }
}
