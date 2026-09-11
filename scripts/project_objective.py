"""Load the project's required optimization callback factory."""
import importlib.util
import sys
from pathlib import Path


def load_objective_factory(project_dir, meta):
    name = meta.get("objective")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("params.yml requires meta.objective")
    if meta.get("direction") not in {"maximize", "minimize"}:
        raise ValueError("meta.direction must be maximize or minimize")
    factory = load_project_callable(project_dir, meta.get("objective_factory"))

    def checked_factory(valid_ds, resolved_config):
        callback = factory(valid_ds, resolved_config)
        if getattr(callback, "name", None) != name:
            raise ValueError(f"Objective callback name must match meta.objective: {name}")
        return callback

    return checked_factory


def load_project_callable(project_dir, reference):
    if not isinstance(reference, str) or ':' not in reference:
        raise ValueError('Factory must be a project Python file:function')
    filename, function = reference.rsplit(':', 1)
    root = Path(project_dir).resolve()
    path = (root / filename).resolve()
    if not path.is_relative_to(root) or path.suffix != '.py':
        raise ValueError('Factory must be a Python file inside project/')
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    spec = importlib.util.spec_from_file_location('wp21_project_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    factory = getattr(module, function, None)
    if not callable(factory):
        raise ValueError(f'Factory {reference!r} is not callable')
    return factory
