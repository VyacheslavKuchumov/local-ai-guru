# Локальное автодополнение в Zed и IntelliJ IDEA

Это серый текст прямо в редакторе, который можно принять по Tab. Это не чат и не агент. Никаких моделей, библиотек и плагинов скрипт автоматически не скачивает и настройки IDE не меняет.

## Запуск в WSL

1. Для машины без CUDA подготовь локальную [Linux CPU-сборку llama.cpp](https://github.com/ggml-org/llama.cpp/releases) с `llama-server` в каталог `~/local-ai-guru-data/runtime/b11968-cpu` (для другого пути укажи `--runtime-dir`). Существующий `python3 scripts/download/runtime.py` готовит CUDA-сборку; на машине с совместимой CUDA можно переиспользовать её с `--preset gpu`.
   Для Ubuntu x86-64 можно отдельно скачать CPU-архив из того же закреплённого релиза:

   ```sh
   mkdir -p ~/local-ai-guru-data/runtime/b11968-cpu
   cd ~/local-ai-guru-data/runtime/b11968-cpu
   curl -fL -O https://github.com/ggml-org/llama.cpp/releases/download/b11968/llama-b11968-bin-ubuntu-x64.tar.gz
   printf '%s  %s\n' 6f9e44cafe6d185e993741de35e2b24a2333132f980dadb378b09ded78a19f2f llama-b11968-bin-ubuntu-x64.tar.gz | sha256sum -c - && tar -xzf llama-b11968-bin-ubuntu-x64.tar.gz
   ```

2. Подготовь локальный GGUF с проверенным происхождением (например, конвертированный из весов издателя). Размер модели выбираешь сам через `--model`; пресеты настраивают runtime и offload, а не скачивают или переключают веса.

   | Пресет | С чего начать |
   | --- | --- |
   | `cpu` (по умолчанию) | [Qwen2.5-Coder-1.5B Base](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B), чтобы подсказки не задерживали набор кода |
   | `gpu` | [Qwen2.5-Coder-7B Base](https://huggingface.co/Qwen/Qwen2.5-Coder-7B), например в Q4_K_M, если модель с контекстом 4096 помещается в VRAM и отвечает достаточно быстро; иначе те же 1.5B |

   Нужен именно Base с Fill-in-the-Middle (FIM), не Instruct и не Qwen3.5/Gemma из чат-профилей. Скрипт проверяет заголовок GGUF, но не распознаёт семейство или способность FIM. Скорость и качество обоих вариантов в редакторах пока не измерены.
3. Останови другой запуск llama.cpp, чтобы не держать две модели в памяти. Из корня репозитория запусти:

```sh
python3 scripts/autocomplete/serve.py --preset cpu --model /path/to/coder-base.gguf --dry-run
python3 scripts/autocomplete/serve.py --preset cpu --model /path/to/coder-base.gguf
```

Для GPU запуск выглядит так: `python3 scripts/autocomplete/serve.py --preset gpu --model /path/to/coder-7b-base.gguf`. Обе модели используют одно и то же имя `qwen2.5-coder-base` в IDE и одну схему FIM Qwen, поэтому менять настройки редакторов при смене размера не нужно.

Сервер работает в терминале до Ctrl+C, с одним слотом и CPU по умолчанию. Для совместимого GPU и GPU-сборки можно явно передать `--preset gpu`: он использует CUDA runtime и offload 99 слоёв. API привязан только к `127.0.0.1:8080`, без ключа. Не публикуй порт, не привязывай его к LAN. Другие процессы на этом компьютере могут обращаться к API. `--offline` отключает сетевую загрузку самим llama.cpp, но не является сетевой изоляцией всей IDE.

Прежде чем подставлять настоящий проект, проверь на синтетическом примере:

```sh
curl --noproxy '*' -fS --max-time 30 http://127.0.0.1:8080/v1/completions \
  -H 'Content-Type: application/json' \
  --data-binary '{"model":"qwen2.5-coder-base","prompt":"<|fim_prefix|>def add(a, b):\n    <|fim_suffix|>\n\nprint(add(2, 3))<|fim_middle|>","max_tokens":24,"temperature":0}'
```

Ожидается HTTP 200 и текст подсказки в `choices[0].text` (например, `return a + b`). Из Windows проверь доступность WSL API командой `curl.exe --noproxy "*" http://127.0.0.1:8080/v1/models`; в ответе должен быть ID `qwen2.5-coder-base`. Если локальный адрес недоступен, проверь [штатный доступ Windows к WSL по localhost](https://learn.microsoft.com/en-us/windows/wsl/networking), а не открывай порт наружу.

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

В актуальной сборке Zed добавь в пользовательский settings.json (объедини с существующими настройками):

```json
{
  "show_edit_predictions": true,
  "edit_predictions": {
    "provider": "open_ai_compatible_api",
    "open_ai_compatible_api": {
      "api_url": "http://127.0.0.1:8080/v1/completions",
      "model": "qwen2.5-coder-base",
      "prompt_format": "qwen",
      "max_output_tokens": 64
    }
  }
}
```

[Документация Zed Edit Prediction](https://zed.dev/docs/ai/edit-prediction#openai-compatible-servers).

## IntelliJ IDEA

В версии IDE и плагина AI Assistant, где доступен собственный провайдер **AI Completion**, открой **Settings → Tools → AI Assistant → Providers & API keys → AI Completion**. Это отдельная настройка, не AI Chat.

- Provider: **OpenAI Compatible**.
- Base URL: `http://127.0.0.1:8080/v1`.
- Model: `qwen2.5-coder-base`.
- Для Qwen: Model context `4096`, Max output tokens `64`; для Sweep/Zeta: `8192` и начальный лимит `256`.
- Prompt schema: FIM для Qwen, если не определилась автоматически. Если в данной версии плагина подходящей схемы нет, не выбирай схему другой модели.
- Если форма требует непустой API key, укажи локальную заглушку, например `local-only`; облачный ключ не нужен. Нажми **Test Connection**, затем **Apply**.

[Документация JetBrains по локальным моделям и AI Completion](https://www.jetbrains.com/help/ai-assistant/use-custom-models.html).

В обоих редакторах проверь на новом тестовом Python-файле: набери начало функции и дождись серой подсказки; Tab должен вставить её. Отключи конкурирующий облачный провайдер подсказок, а для рабочих проектов проверь правила компании и отдельно настройки других AI-функций. Если сервер выключен, локальных подсказок не будет. Реальный запуск на Windows в обоих редакторах ещё не проверен.
