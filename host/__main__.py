import argparse
import sys

from .launcher import LaunchError, launch

parser = argparse.ArgumentParser(description="Launch a registered Strata app.")
parser.add_argument("app")
parser.add_argument("--allow-cpu", action="store_true")
parser.add_argument("--allow-gpu", action="store_true")
parser.add_argument("--mode")
args = parser.parse_args()
try:
    # One byte above the ceiling is enough for the runtime to reject the request.
    result = launch(args.app, sys.stdin.buffer.read(1025), args.allow_cpu, allow_gpu=args.allow_gpu, mode=args.mode)
except LaunchError as error:
    sys.exit(str(error))
sys.stdout.buffer.write(result.stdout)
sys.stderr.buffer.write(result.stderr)
sys.exit(result.returncode)
