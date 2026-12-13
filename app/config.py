from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_url: str = "sqlite:///tib.db"

    telegram_bot_token: str = ""
    telegram_admin_ids: str = ""  # через запятую

    dadata_token: str = ""
    dadata_secret: str = ""

    fixtures_dir: str = "fixtures"

    regions: str = ""    # через запятую; пусто = без фильтра
    keywords: str = ""   # через запятую; пусто = без фильтра

    poll_interval_seconds: int = 300
    # Доставка: False = pull (пользователь сам запрашивает /digest, /new, /today);
    # True = push (автоматическая рассылка каждого нового тендера админам).
    auto_broadcast: bool = False
    http_timeout_seconds: float = 10.0
    contact_discovery_timeout_seconds: float = 30.0

    log_level: str = "INFO"

    # Источник данных для пайплайна
    source: str = "fixture"         # "fixture" | "eis_notices" | "eis_contracts" | "gosplan"
    eis_search_string: str = ""     # пусто = брать из keywords
    eis_fz44: bool = True
    eis_fz223: bool = True          # 223-ФЗ тоже тянем — иначе фильтр по 223 пуст
    # Ширина скана за один опрос: сколько последних извещений загружать
    # с портала ЕИС перед клиентской фильтрацией по региону/ключевым словам.
    # Увеличьте, если регион редкий и попадается менее 1 раза на страницу.
    eis_max_results: int = 20
    eis_reestr_numbers: str = ""    # через запятую, для source=eis_contracts

    # GosPlan API (source=gosplan). Тестовый сервер без ключа: 10 запросов/мин на IP.
    gosplan_base_url: str = "https://v2test.gosplan.info"
    gosplan_api_key: str = ""
    gosplan_max_results: int = 300  # на один запрос и закон

    # Параметры исторического ингеста (построение базы знаний по контрактам)
    history_enabled: bool = False
    history_interval_seconds: int = 3600
    history_search_string: str = ""  # пусто = брать из keywords
    history_fz44: bool = True
    history_fz223: bool = False
    history_max_results: int = 10

    @property
    def admin_ids(self) -> list[int]:
        if not self.telegram_admin_ids.strip():
            return []
        return [int(x.strip()) for x in self.telegram_admin_ids.split(",") if x.strip()]

    @property
    def region_list(self) -> list[str]:
        if not self.regions.strip():
            return []
        return [x.strip() for x in self.regions.split(",") if x.strip()]

    @property
    def keyword_list(self) -> list[str]:
        if not self.keywords.strip():
            return []
        return [x.strip() for x in self.keywords.split(",") if x.strip()]

    @property
    def reestr_number_list(self) -> list[str]:
        if not self.eis_reestr_numbers.strip():
            return []
        return [x.strip() for x in self.eis_reestr_numbers.split(",") if x.strip()]


settings = Settings()
