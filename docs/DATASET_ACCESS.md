# Dataset Access Guide (FAFB / FlyWire)

## 1. Offline synthetic fixtures (no setup)
Works straight away, with no credentials or downloads:
```bash
uv run flywire-agent run --question "Trace LC4 downstream" --root-id 720575940990000001
```

## 2. Offline static public `v783` (no CAVE token)
Download the public `v783` files into `data/flywire_v783/` (gitignored):
- **Neuron annotations (~31.7 MB):** `Supplemental_file1_neuron_annotations.tsv` from [flyconnectome/flywire_annotations](https://github.com/flyconnectome/flywire_annotations).
- **Connectivity edge list (~852 MB):** `proofread_connections_783.feather` from [Zenodo 10676866](https://zenodo.org/records/10676866) (CC BY 4.0).
- **Skeletons (optional, ~5.35 GB):** `sk_lod1_783_healed_ds2.parquet` from [Zenodo 10877326](https://zenodo.org/records/10877326) (CC BY 4.0).

Then query offline:
```bash
uv run flywire-agent resolve --mode static_release --static-dir data/flywire_v783 --cell-type LC4
```

## 3. Authenticated live and historical CAVE
Live `flywire_fafb_production` queries need a Google-authenticated CAVE token:
1. Follow the CAVE authentication guide (`caveclient` token setup via `https://global.daf-apis.com/auth/api/v1/user/token`).
2. Save the token to `~/.cloudvolume/secrets/cave-secret.json`, or export `CAVE_TOKEN`.
3. Run the opt-in live tests: `uv run pytest -m live`.
