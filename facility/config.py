import os
from pathlib import Path
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parents[1]

@dataclass(frozen=True)
class Settings:
    mode: str
    dsn: str
    data_dir: Path
    money_tolerance: str = '1.00'
    days_tolerance: str = '0.01'

    @classmethod
    def load(cls):
        mode = os.getenv('APP_MODE', 'demo')
        if mode not in ('demo', 'internal'):
            raise ValueError('APP_MODE must be demo or internal')
        return cls(mode, os.getenv('DATABASE_URL', f'postgresql://workforce:localdemo@localhost:5432/workforce_{mode}'),
                   Path(os.getenv('DATA_DIR', str(ROOT / 'runtime' / mode))).resolve(),
                   os.getenv('MONEY_TOLERANCE', '1.00'), os.getenv('DAYS_TOLERANCE', '0.01'))
