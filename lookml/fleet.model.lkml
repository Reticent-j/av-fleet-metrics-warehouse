connection: "fleet_warehouse"

include: "/views/*.view.lkml"

datagroup: nightly_build {
  sql_trigger: SELECT max(date_day) FROM marts.fct_trip ;;
  max_cache_age: "24 hours"
}

persist_with: nightly_build

# Trips are the exposure grain. Events join one_to_many; Looker's symmetric aggregates
# use the declared primary keys so trip miles are never double-counted across events.
explore: fct_trip {
  label: "Fleet Trips & Events"
  description: "Exposure (miles, trips) with on-road events, vehicles, depots and releases."

  join: fct_event {
    type: left_outer
    relationship: one_to_many
    sql_on: ${fct_trip.trip_id} = ${fct_event.trip_id} ;;
  }

  join: dim_vehicle {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_trip.vehicle_id} = ${dim_vehicle.vehicle_id} ;;
  }

  join: dim_depot {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_trip.depot_id} = ${dim_depot.depot_id} ;;
  }

  join: dim_release {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_trip.release_id} = ${dim_release.release_id} ;;
  }

  join: dim_date {
    type: left_outer
    relationship: many_to_one
    sql_on: ${fct_trip.date_day} = ${dim_date.date_day} ;;
  }
}
