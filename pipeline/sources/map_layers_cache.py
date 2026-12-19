"""Saved copy of the map layers that come from the survey points.

Added 19-Dec-2026. The Overview map and the Infrastructure map both need
two layers built from the ~430,000 rdps_points survey rows: the station
positions and the track lines (network_map.build_survey_layers()). Both
change only when the survey sheets are re-synced by hand, but the rows
are downloaded on every refresh. If that download fails, the maps used
to be left out for the day.

Now every refresh whose download succeeds writes the two layers to
`<outdir>/map_layers_cache.json`; push_to_supabase.py stores that file in
the `map_layers_cache` table (one row kept; readable only with the
service_role key -- see map_layers_cache_setup.sql, kept outside the
repo). On a day the download fails, aggregate.py reads the saved copy
back and draws both maps with it and with that day's machine positions.
Nothing here ever changes the survey data; the copy is only a cache of
what the pipeline itself built from it.

Table shape, as for the other tables: {id, payload jsonb, updated_at}.
"""
import datetime

import supabase_client

TABLE = "map_layers_cache"
FILE_NAME = "map_layers_cache.json"
VERSION = 1


def make_record(layers, row_count, built_at=None):
    """-> the JSON-ready record stored in the table's `payload`."""
    built_at = built_at or datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    return dict(version=VERSION, builtAt=built_at, rowCount=row_count,
                stationCount=len(layers.get('stations') or {}),
                stations=layers.get('stations') or {},
                tracksByDiv=layers.get('tracksByDiv') or {})


def layers_from_record(record):
    """-> {"stations", "tracksByDiv"} from a stored record, or None if the
    record is missing, of another version, or holds no stations or no
    track lines (never a half-empty map)."""
    if not isinstance(record, dict) or record.get('version') != VERSION:
        return None
    stations, tracks = record.get('stations'), record.get('tracksByDiv')
    if not isinstance(stations, dict) or not stations:
        return None
    if not isinstance(tracks, dict) or not any(tracks.values()):
        return None
    return dict(stations=stations, tracksByDiv=tracks)


def fetch_saved():
    """-> (layers, record) from the table's newest row, or (None, None) if
    the table is empty, missing or unreadable."""
    try:
        got = supabase_client.fetch_latest_payload(TABLE, required=False)
    except supabase_client.SupabaseFetchError:
        return None, None
    if not got:
        return None, None
    record = got[0]
    layers = layers_from_record(record)
    return (layers, record) if layers else (None, None)
