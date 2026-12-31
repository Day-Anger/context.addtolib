# Add to Lib (`context.addtolib`) — 2.0.0

[English version](README.md)

Контекстное меню Kodi: добавление фильмов и сериалов из других аддонов
в библиотеку Kodi в виде `.strm`-ссылок, плюс фоновые сервисы
(обновление эпизодов/сезонов, облачная синхронизация, бэкапы).
Требуется **Kodi 21+ (Omega/Piers)**.

## Установка

- Через репозиторий Day-Anger (с автообновлениями): установите
  `repository.dayanger` из
  [Day-Anger/repository.dayanger](https://github.com/Day-Anger/repository.dayanger)
  (*Установить из zip-файла*), затем установите *Add to Lib* через
  *Установку из репозитория*.
- Вручную: возьмите zip из
  [Releases](https://github.com/Day-Anger/context.addtolib/releases),
  в Kodi — *Установить из zip-файла*.

Kodi-репозиторий (`repository.dayanger`) — отдельный проект: в нём лежит
индекс (`addons.xml` + zip) и он раздаётся через GitHub Pages.

## Происхождение

Основано на Taifxx/xxtrep (последнее изменение кода — декабрь 2016,
v1.0.16; с тех пор заброшено), переписано под Kodi 21+ (Python 3,
новые авторизация/синхронизация). Оригинальные шапки копирайта в файлах
сохранены; см. также `changelog.txt` / `changelog_ru.txt`.

## Учётные данные

Встроенного OAuth-клиента в аддоне нет: оба провайдера — BYOK.

- Dropbox: свой App key (идентификатор PKCE, не секрет) из Dropbox App
  Console, задаётся в настройках (`DBXAPPKEY`).
- Google Drive: собственные OAuth client ID и secret из Google Cloud Console
  (тип клиента `TVs and Limited Input devices`, экран согласия в Production),
  задаются в настройках (`GDCLIENTID` / `GDCLIENTSECRET`).

Уже подключённый бокс продолжает работать с клиентом из своего токена. Токены
доступа и обновления остаются в локальном профиле и не попадают в отчёты,
логи, резервные копии или репозиторий.

## Разработка

- `python tests/run_all.py` — тесты на stdlib `unittest` (модули Kodi
  замоканы в `tests/mock_kodi/`).
- `python build_zip.py [suffix]` — dev-сборки в `Target/`
  (`Target/` в gitignore; релизный zip публикует отдельный проект
  `repository.dayanger`).

## Лицензия

GPL v3 — см. `LICENSE.txt`. Issues и pull requests приветствуются.
