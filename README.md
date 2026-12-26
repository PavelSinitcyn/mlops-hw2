# ДЗ 2 · Iris в Kubernetes

HTTP-сервис из [ДЗ 1](https://github.com/PavelSinitcyn/mlops-hw1) реализует Open Inference Protocol v2. Модель [Ritual-Net/iris-classification](https://huggingface.co/Ritual-Net/iris-classification/tree/273d867c65e8e5fa5c64c23dcf19738282452beb) принимает FP32 `[1,4]` и возвращает три вероятности FP32 `[1,3]`. При сборке `export.py` извлекает веса из ONNX и сравнивает 300 прогнозов с эталонной реализацией.

## Локальная проверка курса

Из корня репозитория запустите подходящий для своей ОС файл проверки. Здесь `hw2` обозначает путь к исполняемому файлу. Нужны kubectl, доступ администратора в выбранном тестовом кластере, стандартный StorageClass с динамическим выделением PVC, metrics-server и доступ к публичным образам для linux/amd64.

```sh
kubectl config current-context
kubectl auth can-i '*' '*' --all-namespaces
kubectl top nodes
hw2 -manifests -no-upload
```

Скрипт сам создаёт временный namespace. Локальный режим не расходует попытку. [check.yaml](check.yaml) задаёт параметры проверки. В манифестах нет фиксированного namespace и правил RBAC.

## Ручное развёртывание

```sh
NS=iris-demo
kubectl create namespace "$NS"
kubectl -n "$NS" apply -f k8s/
kubectl -n "$NS" wait --for=condition=complete job/model-download --timeout=300s
kubectl -n "$NS" rollout status deployment/inference --timeout=300s
kubectl -n "$NS" rollout status deployment/features --timeout=300s
kubectl -n "$NS" get deployment,svc,pods,pvc,hpa
kubectl -n "$NS" logs job/model-download
kubectl -n "$NS" logs -l app=inference --prefix
kubectl -n "$NS" port-forward service/inference 18080:8080
```

В другом терминале из корня проекта:

```sh
URL=http://127.0.0.1:18080/v2/models/iris
curl -fsS "$URL"
curl -fsS "$URL/infer" -H 'Content-Type: application/json' --data-binary @examples/infer.json
```

Ожидаются `model_name=iris`, `model_version=1`, вероятности примерно `[0.99154, 0.00624, 0.00222]`. В том же namespace DNS-адрес сервиса — `http://inference:8080`. После замены Pod нужно заново открыть port-forward.

## Конфигурация и хранение

- Job `model-download` извлекает уже проверенный файл из OCI-образа и атомарно записывает в `/models/iris.json`. Для этого не требуется доступ к Hugging Face из Pod. Повторный запуск проверяет совпадение байтов и не перезаписывает готовый файл.
- Обе реплики монтируют PVC `inference-data` с `readOnly: true`. В кластере с локальным хранилищем используется ReadWriteOnce, поэтому все потребители тома работают на одном узле. Для нескольких узлов с одновременным доступом требуется совместимый с ReadWriteMany класс хранилища и соответствующий режим PVC.
- `MODEL_PATH` и `MODEL_NAME` берутся из `inference-config`. Контейнер ждёт появления файла, загружает веса по заданному пути и выполняет контрольный прогноз до ответа на пробы. Ошибка загрузки не позволяет пройти startupProbe. Адреса readiness и liveness — `/v2/health/ready` и `/v2/health/live`.
- Каждая реплика запрашивает 100m CPU и 64 MiB, лимиты составляют 500m и 256 MiB. HPA использует среднюю загрузку CPU относительно requests, цель 50%, диапазон 2–3, окно стабилизации снижения 30 секунд.
- Команда `./verify.sh iris-verify` создаёт отдельный namespace, проверяет DNS из Pod и запросы через port-forward, пересоздаёт Pod, меняет имя на `iris-test`, восстанавливает его и проверяет обновление и откат. Для повторного запуска используйте новое имя namespace.

## Обновление и откат

[GitHub Actions](.github/workflows/images.yml) публикует отдельные образы с тегами, включающими версию и коммит. Обе версии используют один файл весов. В `GET /v2` меняется `version`, в `GET /v2/models/iris` — `versions`, в ответе inference — `model_version`.

```sh
NS=iris-demo
kubectl -n "$NS" set image deployment/inference inference=ghcr.io/pavelsinitcyn/mlops-hw2:v2-71693d5cc1b6
kubectl -n "$NS" rollout status deployment/inference
kubectl -n "$NS" rollout undo deployment/inference
kubectl -n "$NS" rollout status deployment/inference
```

## Признаки в Redis

Временные значения для стенда задаёт Secret `inference-db`. Пароль в YAML — общедоступный учебный пример, его нельзя использовать для реальных данных. Сервис Redis доступен только в кластере. Обычный запрос от базы не зависит. Для запроса с параметром `feature_key` сервис берёт вектор из ключа `iris:<feature_key>` вместо поля data. Для демонстрации держите активным port-forward.

```sh
NS=iris-demo
URL=http://127.0.0.1:18080/v2/models/iris/infer
curl -fsS "$URL" -H 'Content-Type: application/json' --data-binary @examples/features.json
kubectl -n "$NS" exec deployment/features -- redis-cli SET iris:sample '[1,-1,1.3,1.3]'
curl -fsS "$URL" -H 'Content-Type: application/json' --data-binary @examples/features.json
kubectl -n "$NS" exec deployment/features -- redis-cli SET iris:sample '[-1,1,-1.3,-1.3]'
```

## Проверка масштабирования

При запущенном metrics-server дождитесь появления числа в столбце TARGETS у `kubectl -n iris-demo get hpa`. Выполните `./load-cluster.sh iris-demo`. Скрипт создаёт временный Pod с восемью клиентами HTTP, ждёт трёх готовых реплик, прекращает нагрузку и проверяет возврат к двум. Переход занимает несколько интервалов сбора метрик.

## Контрольные значения для Redis

| Значение `iris:sample` | Вероятности в ответе | Индекс максимума |
|---|---|---:|
| `[-1,1,-1.3,-1.3]` | `[0.991538, 0.006241, 0.002221]` | 0 |
| `[1,-1,1.3,1.3]` | `[0.001023, 0.025761, 0.973216]` | 2 |

Полные значения записаны в `check.yaml`. При недоступности Redis сервер возвращает 503 только для запросов с `feature_key`. Для отсутствующего ключа ответ имеет статус 404.

## Образы

| Версия | Публичный тег | SHA-256 манифеста |
|---|---|---|
| 1 | `ghcr.io/pavelsinitcyn/mlops-hw2:v1-71693d5cc1b6` | `7e0d799a4eeeb31e8ffee518c3891ec686b4d15fefa4535de20382b8e8bd4eed` |
| 2 | `ghcr.io/pavelsinitcyn/mlops-hw2:v2-71693d5cc1b6` | `7a73a843d93863d8bf89eedd13e8c0d084f36aa25dfb661bb532923a3d26b996` |

[Сборка и тестирование обеих версий](https://github.com/PavelSinitcyn/mlops-hw2/actions/runs/51939144819).
