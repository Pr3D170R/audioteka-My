from pathlib import Path
import hashlib

root = Path(__file__).resolve().parent
parts = sorted((root / 'model-parts').glob('*.bin'))
if len(parts) != 21:
    raise RuntimeError('Нужно 21 часть модели')
target = root / 'ru.pt'
with target.open('wb') as output:
    for part in parts:
        output.write(part.read_bytes())
assert hashlib.sha256(target.read_bytes()).hexdigest() == '896ab96347d5bd781ab97959d4fd6885620e5aab52405d3445626eb7c1414b00'
print('Модель ru.pt восстановлена')
