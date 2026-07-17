# rerun-importer-b3d

External [Rerun](https://rerun.io/) importer for AddBiomechanics `.b3d` files.

Drop a `.b3d` file onto the Rerun Viewer to visualise full-subject
biomechanics data — kinematics, markers, GRF, and force plates — across
multiple trials and processing passes.

## How it works

Any executable on `$PATH` whose name starts with `rerun-importer-` is
automatically discovered by the Rerun Viewer as an external importer.

When you drag a `.b3d` file onto the Viewer, the importer:

1. Reads the file using **nimblephysics** (`SubjectOnDisk` lazy reader)
2. Logs subject metadata (mass, height, age, sex) as static scalars
3. Logs each trial's kinematics, markers, GRF, and force plates
4. Streams the RRD data to stdout for the Viewer to ingest

## Data logged

| Data | Entity path | Rerun type |
|------|-------------|------------|
| Subject mass | `{subject}/subject/mass` | `rr.Scalars` (static) |
| Subject height | `{subject}/subject/height` | `rr.Scalars` (static) |
| Kinematics (pos/vel/acc/tau) | `{subject}/trials/{trial}/kinematics/{pass}/{dof}/{field}` | `rr.Scalars` with `TimeColumn` |
| Markers | `{subject}/trials/{trial}/markers` | `rr.Points3D` per frame |
| GRF vectors | `{subject}/trials/{trial}/grf/{body}/force` | `rr.Arrows3D` per frame |
| COP trajectory | `{subject}/trials/{trial}/grf/{body}/cop` | `rr.Points3D` per frame |
| Force plate geometry | `{subject}/trials/{trial}/force_plates/{fp}/corners` | `rr.LineStrips3D` (static) |
| Force plate forces | `{subject}/trials/{trial}/force_plates/{fp}/force` | `rr.Arrows3D` per frame |

## Installation

Requires Python 3.10+.

```bash
# Basic (nimblephysics required at runtime for .b3d files)
pip install git+https://github.com/hudsonburke/rerun-importer-b3d.git

# With nimblephysics for .b3d support
pip install "rerun-importer-b3d[b3d] @ git+https://github.com/hudsonburke/rerun-importer-b3d.git"
```

## Usage

```bash
rerun path/to/subject.b3d
```

Or directly:
```bash
rerun-importer-b3d path/to/subject.b3d
```

## Requirements

- **nimblephysics** — required at runtime for `.b3d` file parsing.
  Available on Linux x86_64 and macOS. Install via `pip install "rerun-importer-b3d[b3d]"`.

## License

MIT
