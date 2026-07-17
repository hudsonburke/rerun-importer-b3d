#!/usr/bin/env python3
"""
Rerun external importer for AddBiomechanics .b3d files.

Handles full-subject b3d files containing multiple trials with kinematics,
markers, ground reaction forces, and force plate data.

Entity path scheme:
  {prefix}/subject/mass              — static subject metadata
  {prefix}/subject/height
  {prefix}/trials/{trial}/markers     — per-frame marker Points3D
  {prefix}/trials/{trial}/kinematics/pos/{dof}
  {prefix}/trials/{trial}/kinematics/vel/{dof}
  {prefix}/trials/{trial}/kinematics/acc/{dof}
  {prefix}/trials/{trial}/grf/{body}  — GRF vectors per contact body
  {prefix}/trials/{trial}/force_plates/{fp}
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import numpy as np
import rerun as rr

try:
    import nimblephysics as nimble
    HAS_NIMBLE = True
except ImportError:
    nimble = None  # type: ignore[assignment]
    HAS_NIMBLE = False


# ---------------------------------------------------------------------------
# B3D logging
# ---------------------------------------------------------------------------

def log_b3d(filepath: str, prefix: str, recording: rr.RecordingStream) -> None:
    """Log a .b3d file to Rerun."""
    if not HAS_NIMBLE:
        recording.log(
            f"{prefix}/error",
            rr.TextLog(
                "nimblephysics is required to parse .b3d files. "
                "Install with: pip install rerun-importer-b3d[b3d]"
            ),
            static=True,
        )
        return

    subject = nimble.biomechanics.SubjectOnDisk(filepath)

    # --- Subject metadata (static) ---
    recording.log(
        f"{prefix}/subject/name",
        rr.TextLog(Path(filepath).stem),
        static=True,
    )
    recording.log(
        f"{prefix}/subject/mass",
        rr.Scalars([subject.getMassKg()]),
        static=True,
    )
    recording.log(
        f"{prefix}/subject/height",
        rr.Scalars([subject.getHeightM()]),
        static=True,
    )

    sex = subject.getBiologicalSex()
    if sex:
        recording.log(f"{prefix}/subject/sex", rr.TextLog(sex), static=True)
    age = subject.getAgeYears()
    if age > 0:
        recording.log(f"{prefix}/subject/age", rr.Scalars([age]), static=True)
    notes = subject.getNotes()
    if notes:
        recording.log(f"{prefix}/subject/notes", rr.TextLog(notes), static=True)

    # --- Trial-level data ---
    num_trials = subject.getNumTrials()
    num_passes = subject.getNumProcessingPasses()

    for t_idx in range(num_trials):
        trial_name = subject.getTrialName(t_idx)
        dt = subject.getTrialTimestep(t_idx)
        trial_len = subject.getTrialLength(t_idx)
        trial_path = f"{prefix}/trials/{trial_name}"

        recording.log(
            f"{trial_path}/info",
            rr.TextLog(f"Trial: {trial_name}, {trial_len} frames, dt={dt:.6f}s"),
            static=True,
        )

        # Read all frames for this trial
        frames = subject.readFrames(
            trial=t_idx,
            startFrame=0,
            numFramesToRead=trial_len,
            includeSensorData=False,
            includeProcessingPasses=True,
        )
        if not frames:
            continue

        # --- Kinematics (one DOF per processing pass) ---
        skel = subject.readSkel(processingPass=0, ignoreGeometry=True)
        dof_names = [skel.getDofByIndex(i).getName() for i in range(skel.getNumDofs())]
        body_names = [skel.getBodyNode(i).getName() for i in range(skel.getNumBodyNodes())]
        n_dofs = len(dof_names)

        for pass_idx in range(num_passes):
            pass_type = str(subject.getProcessingPassType(pass_idx)).split(".")[-1]
            pass_path = f"{trial_path}/kinematics/{pass_type}"

            for dof_idx, dof_name in enumerate(dof_names):
                safe = dof_name.replace("/", "_").replace(" ", "_")
                dof_path = f"{pass_path}/{safe}"
                times = np.array([i * dt for i in range(trial_len)], dtype=np.float64)
                time_col = rr.TimeColumn("time", duration=times)

                for field, label in [("pos", "pos"), ("vel", "vel"), ("acc", "acc"), ("tau", "tau")]:
                    vals = np.array(
                        [frame.processingPasses[pass_idx].__getattribute__(field)[dof_idx]
                         for frame in frames],
                        dtype=np.float64,
                    )
                    recording.send_columns(
                        f"{dof_path}/{label}",
                        indexes=[time_col],
                        columns=[rr.ComponentColumn(
                            descriptor="scalar",
                            component_batch=rr.components.ScalarBatch(vals),
                        )],
                    )

        # --- Ground reaction forces ---
        grf_bodies = list(subject.getGroundForceBodies())
        try:
            for body_name in grf_bodies:
                safe_body = body_name.replace("/", "_").replace(" ", "_")
                # GRF per body per frame
                grf_force = subject.getGroundReactionForce(t_idx, body_name)
                grf_cop = subject.getCenterOfPressure(t_idx, body_name)
                grf_torque = subject.getGroundReactionTorque(t_idx, body_name)

                if grf_force.shape[0] != trial_len:
                    continue

                for f_idx in range(trial_len):
                    rr.set_time("time", duration=f_idx * dt)
                    rr.set_time("frame", sequence=f_idx)

                    recording.log(
                        f"{trial_path}/grf/{safe_body}/force",
                        rr.Arrows3D(
                            vectors=[grf_force[f_idx]],
                            origins=[grf_cop[f_idx]],
                            radii=0.008,
                        ),
                    )
                    recording.log(
                        f"{trial_path}/grf/{safe_body}/cop",
                        rr.Points3D([grf_cop[f_idx]], radii=0.015, colors=[[255, 0, 0]]),
                    )
        except RuntimeError:
            pass

        # --- Markers ---
        marker_names = list(subject.getMarkerNames())
        if marker_names:
            for f_idx in range(trial_len):
                rr.set_time("time", duration=f_idx * dt)
                rr.set_time("frame", sequence=f_idx)

                marker_positions = subject.getMarkerObservation(t_idx, f_idx)
                if marker_positions.shape[0] == len(marker_names) and marker_positions.shape[1] == 3:
                    recording.log(
                        f"{trial_path}/markers",
                        rr.Points3D(
                            marker_positions,
                            labels=marker_names,
                            radii=np.full(len(marker_names), 0.008),
                        ),
                    )

        # --- Force plates ---
        n_plates = subject.getNumForcePlates(t_idx)
        for fp_idx in range(n_plates):
            try:
                fp_center = subject.getForcePlateCenter(t_idx, fp_idx)
                fp_corners = subject.getForcePlateCorners(t_idx, fp_idx)
                fp_path = f"{trial_path}/force_plates/FP_{fp_idx}"

                # Static geometry
                corners_4 = np.array(fp_corners)  # (4, 3)
                line_strip = np.vstack([corners_4, corners_4[0:1]])
                recording.log(
                    f"{fp_path}/corners",
                    rr.LineStrips3D([line_strip]),
                    static=True,
                )

                fp_force = subject.getForcePlateForce(t_idx, fp_idx)
                fp_cop = subject.getForcePlateCenterOfPressure(t_idx, fp_idx)
                fp_moment = subject.getForcePlateMoment(t_idx, fp_idx)

                for f_idx in range(min(len(fp_force), trial_len)):
                    rr.set_time("time", duration=f_idx * dt)
                    rr.set_time("frame", sequence=f_idx)

                    recording.log(
                        f"{fp_path}/force",
                        rr.Arrows3D(
                            vectors=[fp_force[f_idx]],
                            origins=[fp_cop[f_idx]],
                            radii=0.005,
                        ),
                    )
            except (RuntimeError, IndexError):
                continue


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="External Rerun importer for AddBiomechanics .b3d files",
    )
    parser.add_argument("filepath", type=str, nargs="?", help="Path to the .b3d file")
    parser.add_argument("--application-id", type=str)
    parser.add_argument("--opened-application-id", type=str)
    parser.add_argument("--recording-id", type=str)
    parser.add_argument("--opened-recording-id", type=str)
    parser.add_argument("--entity-path-prefix", type=str)
    parser.add_argument("--static", action="store_true", default=False)
    parser.add_argument("--time", type=str, action="append")
    parser.add_argument("--sequence", type=str, action="append")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if not args.filepath:
        parser.print_help()
        sys.exit(1)

    ext = Path(args.filepath).suffix.lower()
    if ext != ".b3d" or not os.path.isfile(args.filepath):
        sys.exit(rr.EXTERNAL_IMPORTER_INCOMPATIBLE_EXIT_CODE)

    app_id = args.application_id or args.filepath
    rr.init(app_id, recording_id=args.recording_id)
    recording = rr.get_global_data_recording()
    if recording is None:
        recording = rr.RecordingStream(application_id=app_id, recording_id=args.recording_id)
    recording.stdout()

    prefix = args.entity_path_prefix or Path(args.filepath).stem
    log_b3d(args.filepath, prefix, recording)


if __name__ == "__main__":
    main()
