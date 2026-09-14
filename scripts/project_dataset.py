"""Load project-owned dataset adapters without assuming a storage format."""
from pathlib import Path

from project_objective import load_project_callable


def load_dataset(project_dir, meta, model_config):
    """Construct a callable dataset using the configured class or legacy factory.

    The entry point receives (project_dir: Path, meta: dict, model_config: dict).
    Its result must return unbatched (train_ds, val_ds) when called. HGQ
    finalization additionally calls get_train_array() for range tracing.
    """
    reference = meta.get('dataset_factory')
    if not reference:
        raise ValueError('params.yml requires meta.dataset_factory, e.g. dataset.py:NpzDataset')
    factory = load_project_callable(project_dir, reference)
    dataset = factory(Path(project_dir).resolve(), meta, model_config)
    if not callable(dataset):
        raise TypeError('Dataset adapter must be callable and return unbatched (train_ds, val_ds)')
    return dataset
