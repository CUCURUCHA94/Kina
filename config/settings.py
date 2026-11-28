"""Configuracion de todos los ajustes cargados desde el entorno"""
# pylint: disable=too-few-public-methods
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import os
#--| Terceros
from dotenv import load_dotenv

#----| Calculamos la ruta raíz del proyecto subiendo dos niveles
BASE_DIR: Path = Path(__file__).resolve().parent.parent

#----| Cargamos las variables de entorno desde el archivo .env
env_path: Path = BASE_DIR / '.env'
if env_path.exists():
    load_dotenv(dotenv_path=env_path)


#----| Clase Settings
class Settings:
    """Clase para gestionar la configuración de la aplicación.

    Carga y valida las variables de entorno para la base de datos PostgreSQL,
    el bot de Telegram y las rutas del sistema de archivos.
    """

    #----| Rutas
    BASE_DIR: Path = BASE_DIR
    LOGS_DIR: Path = BASE_DIR / 'logs'
    SQL_DIR: Path = BASE_DIR / 'sql'

    #----| Variables PostgresSQL
    DB_HOST: str = os.getenv('DB_HOST', 'localhost')
    DB_PORT: int = int(os.getenv('DB_PORT', '5432'))
    DB_NAME: str = os.getenv('DB_NAME', 'kina')
    DB_USER: str = os.getenv('DB_USER', 'postgres')
    DB_PASSWORD: str = os.getenv('DB_PASSWORD', '')

    #----| Telegram
    TELEGRAM_BOT_TOKEN: str = os.getenv('TELEGRAM_BOT_TOKEN', '')
    TELEGRAM_USER_ID: int = int(os.getenv('TELEGRAM_USER_ID', '0'))

    #----| Modelos IA
    GROQ_API_KEY: str = os.getenv('GROQ_API_KEY', '')
    GROQ_MODEL: str = os.getenv('GROQ_MODEL', 'openai/gpt-oss-120b')
    GROQ_MODELS: list[str] = [
        m.strip() for m in os.getenv('GROQ_MODELS', '').split(',')
        if m.strip()
    ] or [GROQ_MODEL]
    GEMINI_API_KEY: str = os.getenv('GEMINI_API_KEY', '')
    GEMINI_MODEL: str = os.getenv('GEMINI_MODEL', 'gemini-3.8-flash')
    GEMINI_MODELS: list[str] = [
        m.strip() for m in os.getenv('GEMINI_MODELS', '').split(',')
        if m.strip()
    ] or [GEMINI_MODEL]


    #----| Entorno
    ENVIRONMENT: str = os.getenv('ENVIRONMENT', 'development')

    #----| Método de clases
    @classmethod
    def ensure_directories(cls) -> None:
        """Crea las carpetas del sistema si no existen en el disco.

        Verifica e inicializa los directorios de todas las carpetas importantes
        necesarias para la ejecución del código como dentro de data, logs, etc.
        Se irán actualizando segun se vayan necesitando

        Args:
            cls (Settings): La propia clase Settings pasada automáticamente por el decorador.
        Returns:
            None: No devuelve ningún valor, solo realiza modificaciones en el sistema de archivos.
        """
        cls.LOGS_DIR.mkdir(parents=True, exist_ok=True)

    #----| Validación (se ejecuta al importar settings)
    _obligatorias = {
        'TELEGRAM_BOT_TOKEN': TELEGRAM_BOT_TOKEN,
        'TELEGRAM_USER_ID': TELEGRAM_USER_ID,
        'GROQ_API_KEY': GROQ_API_KEY,
        'GEMINI_API_KEY': GEMINI_API_KEY
    }
    _faltantes = [n for n, v in _obligatorias.items()
                    if v is None
                    or (isinstance(v, str) and not v.strip())
                    or (n == 'TELEGRAM_USER_ID' and v == 0)]
    if _faltantes:
        raise SystemExit('Faltan variables en el .env: ' +
                            ', '.join(_faltantes))
    del _obligatorias, _faltantes


## -- ## -- ## -- ## --| INICIALIZACIÓN |-- ## -- ## -- ## -- ##
settings: Settings = Settings()
settings.ensure_directories()
