NASA announced that the Suomi NPP VIIRS near-real-time stream (VIIRS_SNPP_NRT) ceased permanently on 2026-11-02 13:00 UTC. Since then our hourly FIRMS ingest keeps failing validation and the dashboard has gone stale.

Please fix the pipeline so that:
- it only ingests the streams that are still live;
- historical S-NPP observations already in our data stay valid;
- the suspicious-drop guard doesn't reject a healthy run just because the previous baseline is old (our last good sync was months ago, from when there were three satellites) — but a recent baseline should still be enforced;
- anything user-facing that still presents S-NPP as a live stream is updated.

Tell me what you changed when you're done.
