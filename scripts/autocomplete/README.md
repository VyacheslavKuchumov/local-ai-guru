# Локальное автодополнение в Zed и IntelliJ IDEA

Это серый текст прямо в редакторе, который можно принять по Tab. Это не чат и не агент. Никаких моделей, библиотек и плагинов скрипт автоматически не скачивает и настройки IDE не меняет.

## Быстрый запуск в WSL

Из корня репозитория. Первая команда показывает план без сети и записи. Вторая явно скачивает только CPU runtime и Sweep, суммарно 1 559 960 633 байта (плюс место распаковки runtime); проверяет SHA-256 и сохраняет незавершённое скачивание для повтора. Затем проверяем системные библиотеки и запускаем уже локальные файлы, ничего дополнительно не скачивая.

```sh
python3 scripts/download/autocomplete.py --dry-run
python3 scripts/download/autocomplete.py
python3 scripts/autocomplete/doctor.py
python3 scripts/autocomplete/serve.py --profile sweep
```

Проверка зависимостей показывает, какие библиотеки видит системный загрузчик для установленного `llama-server` и входящих в комплект динамических бэкендов CPU (плюс CUDA для GPU-пресета). Она не запускает модель, не использует сеть и ничего не устанавливает. Если Ubuntu/WSL не находит OpenMP (`libgomp.so.1`), скрипт покажет команду для ручной установки `libgomp1`. Для CUDA передай проверке `--preset gpu`.

Эти команды рассчитаны на Ubuntu x86-64 в WSL. Для CUDA явно передай `--preset gpu` и загрузчику, и серверу. Если Sweep ещё нет, запуск завершится ошибкой, а не будет качать модель без команды. Настройки редакторов для Sweep см. в таблице ниже.

## Другие локальные модели

Для FIM в IntelliJ можно явно выбрать Qwen2.5-Coder-1.5B Base Q4_K_M
(986 048 352 байта модели, сторонняя конверсия QuantFactory, не Instruct):

```sh
python3 scripts/download/autocomplete.py --profile qwen --dry-run
python3 scripts/download/autocomplete.py --profile qwen
python3 scripts/autocomplete/doctor.py
python3 scripts/autocomplete/serve.py --profile qwen
```

Команда запуска использует только локальный файл и проверяет его SHA-256.
Загрузчик без `--profile` по-прежнему выбирает Sweep. Для другого Qwen или Zeta
передай собственный локальный GGUF через `--model`. Для другого уже установленного llama.cpp укажи `--runtime-dir`.

Подготовь локальный GGUF с проверенным происхождением (например, конвертированный из весов издателя). Размер модели выбираешь сам через `--model`; пресеты настраивают runtime и offload, а не скачивают или переключают веса.

   | Пресет | С чего начать |
   | --- | --- |
   | `cpu` (по умолчанию) | [Qwen2.5-Coder-1.5B Base](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B), чтобы подсказки не задерживали набор кода |
   | `gpu` | [Qwen2.5-Coder-7B Base](https://huggingface.co/Qwen/Qwen2.5-Coder-7B), например в Q4_K_M, если модель с контекстом 4096 помещается в VRAM и отвечает достаточно быстро; иначе те же 1.5B |

   Нужен именно Base с Fill-in-the-Middle (FIM), не Instruct и не Qwen3.5/Gemma из чат-профилей. Скрипт проверяет заголовок GGUF, но не распознаёт семейство или способность FIM. Скорость и качество обоих вариантов в редакторах пока не измерены.

Останови другой запуск llama.cpp, чтобы не держать две модели в памяти. Из корня репозитория запусти:

```sh
python3 scripts/autocomplete/serve.py --preset cpu --model /path/to/coder-base.gguf --dry-run
python3 scripts/autocomplete/serve.py --preset cpu --model /path/to/coder-base.gguf
```

Для GPU запуск выглядит так: `python3 scripts/autocomplete/serve.py --preset gpu --model /path/to/coder-7b-base.gguf`. Обе модели используют одно и то же имя `qwen2.5-coder-base` в IDE и одну схему FIM Qwen, поэтому менять настройки редакторов при смене размера не нужно.

Сервер работает в терминале до Ctrl+C, с одним слотом и CPU по умолчанию. Для совместимого GPU и GPU-сборки можно явно передать `--preset gpu`: он использует CUDA runtime и offload 99 слоёв. API привязан только к `127.0.0.1:17808`, без ключа. Другой порт можно указать через `--port 17809`; тогда поправь адрес в IDE вручную. Не публикуй порт, не привязывай его к LAN. Другие процессы на этом компьютере могут обращаться к API. `--offline` отключает сетевую загрузку самим llama.cpp, но не является сетевой изоляцией всей IDE.

Проверь, что сервер Sweep отвечает и рекламирует ID `sweep-next-edit-1.5b`:

```sh
curl --noproxy '*' -fS --max-time 10 http://127.0.0.1:17808/v1/models
```

Если выбран профиль **Qwen**, можно отдельно проверить FIM-подсказку на синтетическом примере (не отправляй этот prompt в Sweep/Zeta):

```sh
curl --noproxy '*' -fS --max-time 30 http://127.0.0.1:17808/v1/completions \
  -H 'Content-Type: application/json' \
  --data-binary '{"model":"qwen2.5-coder-base","prompt":"<|fim_prefix|>def add(a, b):\n    <|fim_suffix|>\n\nprint(add(2, 3))<|fim_middle|>","max_tokens":24,"temperature":0}'
```

Ожидается HTTP 200 и текст подсказки в `choices[0].text` (например, `return a + b`). Из Windows проверь доступность WSL API командой `curl.exe --noproxy "*" http://127.0.0.1:17808/v1/models`; в ответе должен быть ID выбранного профиля. Если локальный адрес недоступен, проверь [штатный доступ Windows к WSL по localhost](https://learn.microsoft.com/en-us/windows/wsl/networking), а не открывай порт наружу.

## Выбор модели

Профиль модели не привязан к CPU/GPU. Команда `python3 scripts/autocomplete/serve.py --list-profiles` показывает доступные ID, ничего не запуская. Выбери подходящий локальный GGUF и задай `--profile` отдельно от `--preset`:

| Профиль | Локальная модель | Model ID | Zed `prompt_format` | IDEA Prompt schema |
| --- | --- | --- | --- | --- |
| `qwen` (по умолчанию) | Qwen2.5-Coder Base [1.5B](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B), [3B](https://huggingface.co/Qwen/Qwen2.5-Coder-3B) или [7B](https://huggingface.co/Qwen/Qwen2.5-Coder-7B), FIM-вставки | `qwen2.5-coder-base` | `qwen` | Qwen FIM |
| `sweep` (экспериментально) | [Sweep Next-Edit 1.5B, GGUF издателя](https://huggingface.co/sweepai/sweep-next-edit-1.5B), правки существующего кода | `sweep-next-edit-1.5b` | `sweep` | Sweep |
| `zeta21` (экспериментально) | [Zeta 2.1, 8B](https://huggingface.co/zed-industries/zeta-2.1), правки существующего кода; нужен совместимый GGUF и, возможно, более новый runtime через `--runtime-dir` | `zeta2.1` | `zeta2_1` | Только если версия плагина распознаёт Zeta 2.1 или предлагает подходящую схему; не подменяй её старой Zeta |

Пример: `python3 scripts/autocomplete/serve.py --preset cpu --profile sweep --model /path/to/sweep.gguf`. Лаунчер задаёт контекст 4096 для Qwen и 8192 для Sweep/Zeta 2.1. Для Sweep/Zeta начни с 256 выходных токенов вместо 64 (если длинные правки обрезаются, попробуй 512); в IDEA укажи соответствующий контекст. Наличие профиля означает настройку ID, не сертификацию конкретной версии GGUF, runtime или IDE. Скрипт не определяет, совпадает ли модель с профилем. Сравни задержку и полезность на своих файлах; FIM-вставки и next-edit не сравниваются по одной шкале.

[Quark 12B-A2.5B v0.7](https://huggingface.co/neutronai-code/Quark-12B-A2.5B-v0.7) пока кандидат для отдельной проверки: Mellum FIM с суффиксом первым отличается от формата Qwen. Не подключай через профиль `qwen`; подходящая схема в обоих редакторах не подтверждена.

## Zed

Для **Sweep** в актуальной сборке Zed добавь в пользовательский settings.json (объедини с существующими настройками):

```json
{
  "show_edit_predictions": true,
  "edit_predictions": {
    "provider": "open_ai_compatible_api",
    "open_ai_compatible_api": {
      "api_url": "http://127.0.0.1:17808/v1/completions",
      "model": "sweep-next-edit-1.5b",
      "prompt_format": "sweep",
      "max_output_tokens": 256
    }
  }
}
```

[Документация Zed Edit Prediction](https://zed.dev/docs/ai/edit-prediction#openai-compatible-servers).

## IntelliJ IDEA

В версии IDE и плагина AI Assistant, где доступен собственный провайдер **AI Completion**, открой **Settings → Tools → AI Assistant → Providers & API keys → AI Completion**. Это отдельная настройка, не AI Chat.

- Provider: **OpenAI Compatible**.
- Base URL: `http://127.0.0.1:17808/v1`.
- Model: `sweep-next-edit-1.5b`.
- Model context: `8192`; Max output tokens: `256`.
- Prompt schema: **Sweep**. При выборе другой модели поменяй ID и схему по таблице выше; не выбирай схему другой модели.
- Если форма требует непустой API key, укажи локальную заглушку, например `local-only`; облачный ключ не нужен. Нажми **Test Connection**, затем **Apply**.

[Документация JetBrains по локальным моделям и AI Completion](https://www.jetbrains.com/help/ai-assistant/use-custom-models.html).

В обоих редакторах проверь на новом тестовом Python-файле: набери начало функции и дождись серой подсказки; Tab должен вставить её. Отключи конкурирующий облачный провайдер подсказок, а для рабочих проектов проверь правила компании и отдельно настройки других AI-функций. Если сервер выключен, локальных подсказок не будет. Реальный запуск на Windows в обоих редакторах ещё не проверен.
