"""Runs a simulation in a separate process, so the window stays responsive and the run can be cancelled.

    python -m freeshape.sim_worker job_folder

The folder holds part.brep and setup.json (simulation.setup_to_dict, or heat_setup_to_dict for heat). The worker
writes result.npz, or error.txt with a message for the user. Progress goes to job_folder/progress (one line per step, DONE at the end) and to stdout
as lines starting with '@@FS '.
"""
import os
import sys


def main():
    run(sys.argv[1])


def run(job):
    def say(text):
        try:
            with open(os.path.join(job, "progress"), "a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError:
            pass
        try:
            if sys.stdout is not None:
                sys.stdout.write(f"\n@@FS {text}\n")
                sys.stdout.flush()
        except Exception:
            pass
    try:
        import json
        from freeshape import kernel as K, simulation as sim
        say("Reading the part")
        (shape,) = K.import_brep(os.path.join(job, "part.brep"))[:1]
        with open(os.path.join(job, "setup.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        out = os.path.join(job, "result.npz")
        if d.get("kind") == "heat":
            res = sim.run_heat(shape, sim.heat_setup_from_dict(d), progress=say)
            say("Saving the results")
            sim.save_heat_result(res, out)
        else:
            res = sim.run(shape, sim.setup_from_dict(d), progress=say)
            say("Saving the results")
            sim.save_result(res, out)
    except Exception as e:                       # SimulationError, a mesh gmsh can't make, anything: tell the user
        msg = str(e) if e.__class__.__name__ == "SimulationError" else f"The simulation failed: {e}"
        try:
            with open(os.path.join(job, "error.txt"), "w", encoding="utf-8") as fh:
                fh.write(msg)
        except OSError:
            pass
    say("DONE")


if __name__ == "__main__":
    main()
