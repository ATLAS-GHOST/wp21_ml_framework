"""Export project-selected container environments for downstream GitLab jobs."""
import re
import sys
from pathlib import Path

import yaml


def main():
    """Read meta.env_name and meta.environments; output dotenv-safe assignments."""
    meta         = yaml.safe_load(Path(sys.argv[1]).read_text())['meta']
    environments = meta['environments']
    selected     = {'train': meta['env_name'], **{name: environments[name]
                    for name in ('mlflow', 'hls4ml', 'da4ml', 'alkaid')}}
    for task, name in selected.items():
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', name):
            raise ValueError(f'Invalid environment name for {task}: {name!r}')
        print(f'WP21_{task.upper()}_ENV={name}')


if __name__ == '__main__':
    main()
