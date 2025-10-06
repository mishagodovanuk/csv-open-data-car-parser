# vehicle_counter — Windows

CLI-утиліта для **потокової** обробки **дуже великих CSV** (навіть >1 ГБ) з роздільником `;`. Працює напряму з `.csv` і `.csv.gz`, показує **живий прогресбар**, автоматично визначає кодування (UTF‑8/CP1251 тощо) і **зберігає всі підібрані (matched) рядки** до `output/{REG_YEAR}.csv`.

---

## Що саме рахуємо
Зараховуємо кожний запис, де різниця між роком реєстрації `D_REG` (беремо **лише рік**) і роком випуску `MAKE_YEAR` **від 0 до `max-diff`** (за замовчуванням 10) **включно**.

- Стандартна логіка: `diff = REG_YEAR - MAKE_YEAR` → зараховуємо, якщо `0 ≤ diff ≤ max-diff`.
- Альтернатива: абсолютна різниця `|REG_YEAR - MAKE_YEAR| ≤ max-diff` за прапорцем `--abs-diff`.

Кожний файл, що обробляється, **дописує matched-рядки** у `output/{REG_YEAR}.csv`. Якщо у файлі жодного валідного `D_REG` — створиться `output/unknown_year.csv` (із заголовком).

---

## Вимоги
- **Windows 10 / 11**
- **Python 3.8+**
- Рекомендовано ~2× вільного місця від розміру найбільшого CSV (для буферів ОС).

---

## Встановлення (Windows)

### 1) Встановити Python
1. Завантаж з офіційного сайту: https://www.python.org/downloads/windows/
2. Під час інсталяції обов’язково постав галочку **“Add Python to PATH”**.

### 2) Клонувати/розпакувати проєкт
```
<папка-проєкту>  │  README.md
  │  requirements.txt
  └─ vehicle_counter      __init__.py
      __main__.py
      cli.py
      csv_counter.py
  └─ data\        ← сюди клади .csv / .csv.gz
  └─ output\      ← тут з’являтимуться результати (створюється автоматично)
```

### 3) (Рекомендується) Створити віртуальне оточення
**PowerShell:**
```powershell
cd <папка-проєкту>
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```
> Якщо PowerShell блокує запуск скриптів:
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
> ```

**CMD (Командний рядок):**
```bat
cd <папка-проєкту>
py -m venv .venv
.\.venv\Scriptsctivate.bat
```

### 4) Встановити залежності
```powershell
pip install -r requirements.txt
```
Використовуються:
- `tqdm` — живий прогресбар (ETA, MB/s);
- `chardet` — краща автодетекція кодування.

---

## Запуск (Windows)

> Запускати з **кореня проєкту** (де лежить папка `vehicle_counter\`).  
> У прикладах нижче використовуємо **PowerShell**; у CMD синтаксис схожий.

### Обробити всі файли в `.\data` (за замовчуванням: `*.csv` + `*.csv.gz`)
```powershell
py -m vehicle_counter --data-dir .\data
```

### Обробити лише `.csv`
```powershell
py -m vehicle_counter --data-dir .\data --pattern "*.csv"
```

### Обробити лише `.csv.gz`
```powershell
py -m vehicle_counter --data-dir .\data --pattern "*.csv.gz"
```

### Обробити конкретний файл
```powershell
py -m vehicle_counter --data-dir .\data --pattern "cars_2023.csv"
```

### Інша папка для вихідних файлів
```powershell
py -m vehicle_counter --data-dir .\data --output-dir "D:\out"
```

### JSON-звіт про підсумки
```powershell
py -m vehicle_counter --data-dir .\data --report result.json
```

---

## Усі параметри CLI
```text
--data-dir PATH         Папка з даними (обов’язково).
--pattern GLOB          Шаблон файлів. За замовчуванням: "*.csv*"
                        (включає .csv і .csv.gz).
--max-diff N            Максимальна різниця років (дефолт 10).
--abs-diff              Використовувати |REG_YEAR - MAKE_YEAR| ≤ max-diff.
--encoding NAME         Примусове кодування (utf-8, cp1251 тощо). Інакше авто.
--report PATH           Зберегти підсумковий JSON.
--quiet                 Менше логів у консоль.

--no-progress           Вимкнути прогресбар (за замовчуванням увімкнений).
--progress-interval N   Як часто друкувати fallback-прогрес (у рядках),
                        якщо tqdm недоступний. Дефолт: 10 000.

--output-dir PATH       Куди зберігати підібрані рядки. За замовчуванням: .\output
--no-output             Вимкнути запис у вихідні файли.
```

---

## Формат CSV (вхід)
- Роздільник — **`;`**, лапки — `"`
- Ключові колонки: **`D_REG`**, **`MAKE_YEAR`**
- Допустимі формати `D_REG`:  
  - `DD.MM.YYYY` (напр. `28.04.2023`)  
  - `DD.MM.YY` (напр. `28.04.23`)  
  - або просто `YYYY`
- `MAKE_YEAR` — ціле число в межах `[1900, поточний_рік+1]`

---

## Вихідні файли (`output\{REG_YEAR}.csv`)
- Усі **matched**-рядки, записані в тому ж семіколонному форматі, що й вхід.
- Якщо за весь файл не знайдено валідний `D_REG` → `output\unknown_year.csv` (створюється з заголовком).
- Файли створюються у **режимі дописування** (append): повторні запуски з тим самим роком додають рядки.

---

## Продуктивність та поради
- Великі файли читаються **построково** (streaming) — RAM не забивається.
- Для **незжатих `.csv`** прогресбар оновлюється за **реальними байтами** з файлу.
- Для **`.csv.gz`** показуємо прогрес **по рядках** (зжаті байти не відповідають оригіналу).
- Якщо є помилка `UnicodeDecodeError`, запусти з `--encoding cp1251` (часто допомагає для даних у Windows‑1251).
---

## Приклади “під ключ” (PowerShell)

**1) Усе з папки `data` з прогресом і виходом у `output` (за замовч.)**
```powershell
py -m vehicle_counter --data-dir .\data --output-dir ./output
```

**2) Тільки `.csv`, абсолютна різниця не більше 8 років, звіт у JSON**
```powershell
py -m vehicle_counter --data-dir .\data --pattern "*.csv" --abs-diff --max-diff 8 --report result.json --output-dir ./output
```

**3) Один файл, свій вихідний каталог, “тихий” режим**
```powershell
py -m vehicle_counter --data-dir .\data --pattern "cars_2020.csv" --output-dir "D:\export" --quiet --output-dir ./output
```

**4) Примусове кодування CP1251**
```powershell
py -m vehicle_counter --data-dir .\data --encoding cp1251 --output-dir ./output
```

---

## Усунення неполадок (Windows)

- **`No module named venv`** — поставити модуль віртуального оточення:
  ```powershell
  py -m pip install --user virtualenv
  py -m virtualenv .venv
  .\.venv\Scripts\Activate.ps1
  ```

- **Скрипт активації блокується PowerShell**:
  ```powershell
  Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
  ```

- **`UnicodeDecodeError` / “кракозябри”** у вхідних файлах → спробувати:
  ```powershell
  py -m vehicle_counter --data-dir .\data --encoding cp1251
  ```

- **Немає прогресбару** → встанови `tqdm` (він вже в `requirements.txt`):
  ```powershell
  pip install tqdm
  ```

---