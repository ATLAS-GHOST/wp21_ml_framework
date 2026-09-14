"""Run a generated Vitis project and parse its XML report without hls4ml/Keras."""
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET


def parse_report(path):
    root   = ET.parse(path).getroot()
    result = {}
    for metric, field in {'LUT': 'LUT', 'FF': 'FF', 'DSP': 'DSP', 'BRAM': 'BRAM_18K'}.items():
        value = root.findtext(f'.//AreaEstimates/Resources/{field}')
        if value is None:
            raise ValueError(f'Missing synthesis resource {field}')
        result[metric] = int(value)
    value = root.findtext('.//SummaryOfOverallLatency/Worst-caseLatency')
    if value is None:
        raise ValueError('Missing synthesis worst-case latency')
    result['latency_cycles'] = int(value)
    return result


def synthesize(build_dir, settings):
    executable = shutil.which('vitis_hls')
    if executable is None:
        candidate = Path('/opt/Xilinx/Vitis_HLS/2024.1/bin/vitis_hls')
        if candidate.is_file():
            executable = str(candidate)
    if executable is None:
        raise RuntimeError('vitis_hls must be installed and on PATH')
    version = subprocess.run([executable, '-version'], capture_output=True, text=True)
    (build_dir / 'tool-version.txt').write_text(version.stdout + version.stderr)
    with (build_dir / 'synthesis.log').open('w') as stream:
        subprocess.run([executable, '-f', 'build_prj.tcl', 'reset=1', 'csim=0',
                        'synth=1', 'cosim=0', 'validation=0', 'export=0', 'vsynth=0'],
                       cwd=build_dir, stdout=stream, stderr=subprocess.STDOUT, check=True)
    reports = list(build_dir.glob(f"**/syn/report/{settings['top']}_csynth.xml"))
    if len(reports) != 1:
        raise RuntimeError(f'Expected one top-level synthesis report, found {len(reports)}')
    if not list(build_dir.glob('**/syn/vhdl/*.vhd')):
        raise RuntimeError('Synthesis produced no VHDL files')
    return parse_report(reports[0])
