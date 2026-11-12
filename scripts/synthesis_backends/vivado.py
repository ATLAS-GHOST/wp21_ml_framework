"""Build converter-generated RTL with Vivado, keeping synthesis/implementation separate from conversion."""
import json
from pathlib import Path
import shutil
import subprocess

import math

# The generated script includes out-of-context synthesis, placement and routing.
REPORT_TCL = '''source build_vivado_prj.tcl
set output [open pipeline_metrics.json w]
puts $output "\\{"
puts $output "\\\"LUT\\\": [llength [get_cells -hier -filter {IS_PRIMITIVE == 1 && REF_NAME =~ LUT*}]],"
puts $output "\\\"FF\\\": [llength [get_cells -hier -filter {IS_PRIMITIVE == 1 && REF_NAME =~ FD*}]],"
puts $output "\\\"DSP\\\": [llength [get_cells -hier -filter {IS_PRIMITIVE == 1 && REF_NAME =~ DSP*}]],"
puts $output "\\\"BRAM_primitives\\\": [llength [get_cells -hier -filter {IS_PRIMITIVE == 1 && REF_NAME =~ RAMB*}]],"
set worst_path [get_timing_paths -delay_type max -max_paths 1]
if {[llength $worst_path] == 0} {error "No timing path found"}
puts $output "\\\"worst_setup_slack_ns\\\": [get_property SLACK $worst_path]"
puts $output "\\}"
close $output
'''


def synthesize(build_dir, settings):
    executable = shutil.which('vivado')
    if not executable:
        candidate = Path('/opt/Xilinx/Vivado/2024.1/bin/vivado')
        if candidate.is_file():
            executable = str(candidate)
    if not executable:
        raise RuntimeError('Vivado must be available for RTL synthesis')
    if not (build_dir / 'build_vivado_prj.tcl').is_file():
        raise FileNotFoundError('Missing generated Vivado build script')
    (build_dir / 'pipeline_build.tcl').write_text(REPORT_TCL)
    version = subprocess.run([executable, '-version'], capture_output=True, text=True)
    (build_dir / 'tool-version.txt').write_text(version.stdout + version.stderr)
    with (build_dir / 'synthesis.log').open('w') as stream:
        subprocess.run([executable, '-mode', 'batch', '-source', 'pipeline_build.tcl'],
                       cwd=build_dir, stdout=stream, stderr=subprocess.STDOUT, check=True)
    result = json.loads((build_dir / 'pipeline_metrics.json').read_text())
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in result.values()):
        raise ValueError('Synthesis metrics must be finite numbers')
    return result
