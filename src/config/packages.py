"""
Packages Configuration - Subscription packages for AI Trading Bot
"""
from dataclasses import dataclass
from enum import Enum


class PackageDuration(Enum):
    """Package duration types"""
    HOURS_5 = "5_hours"
    DAY_1 = "1_day"
    DAY_3 = "3_days"
    WEEK_1 = "1_week"
    MONTH_1 = "1_month"


@dataclass
class Package:
    """Subscription package data"""
    duration: PackageDuration
    name_ru: str
    name_en: str
    price_rub: float
    price_usd: float
    features: list[str]
    
    @property
    def button_text(self) -> str:
        """Get button text format"""
        return f"{self.name_ru} | {int(self.price_rub)}₽ (${self.price_usd:.2f})"
    
    @property
    def confirm_text(self) -> str:
        """Get confirmation text format"""
        return f"Вы хотите оплатить пакет {self.name_ru} за {int(self.price_rub)}₽ (${self.price_usd:.2f})?"


# All available packages
PACKAGES = {
    PackageDuration.HOURS_5: Package(
        duration=PackageDuration.HOURS_5,
        name_ru="5 часов",
        name_en="5 Hours",
        price_rub=70.0,
        price_usd=0.78,
        features=[
            "🤖 Торговля через ИИ",
            "📡 Вспомогательные сигналы от ИИ",
            "⚡ Автоматический трейдинг",
            "🎯 Автономная работа бота",
            "📊 Автоматический расчет TP/SL",
            "🔔 Уведомления о сделках"
        ]
    ),
    PackageDuration.DAY_1: Package(
        duration=PackageDuration.DAY_1,
        name_ru="1 день",
        name_en="1 Day",
        price_rub=129.0,
        price_usd=1.43,
        features=[
            "🤖 Торговля через ИИ",
            "📡 Вспомогательные сигналы от ИИ",
            "⚡ Автоматический трейдинг",
            "🎯 Автономная работа бота",
            "📊 Автоматический расчет TP/SL",
            "🔔 Уведомления о сделках"
        ]
    ),
    PackageDuration.WEEK_1: Package(
        duration=PackageDuration.WEEK_1,
        name_ru="1 Неделя",
        name_en="1 Week",
        price_rub=599.0,
        price_usd=6.66,
        features=[
            "🤖 Торговля через ИИ",
            "📡 Вспомогательные сигналы от ИИ",
            "⚡ Автоматический трейдинг",
            "🎯 Автономная работа бота",
            "📊 Автоматический расчет TP/SL",
            "🔔 Уведомления о сделках",
            "📈 Расширенная аналитика",
            "💎 Приоритетная поддержка"
        ]
    ),
    PackageDuration.MONTH_1: Package(
        duration=PackageDuration.MONTH_1,
        name_ru="1 Месяц",
        name_en="1 Month",
        price_rub=2599.0,
        price_usd=28.88,
        features=[
            "🤖 Торговля через ИИ",
            "📡 Вспомогательные сигналы от ИИ",
            "⚡ Автоматический трейдинг",
            "🎯 Автономная работа бота",
            "📊 Автоматический расчет TP/SL",
            "🔔 Уведомления о сделках",
            "📈 Расширенная аналитика",
            "💎 Приоритетная поддержка",
            "🎁 Бонусные сигналы",
            "🚀 Максимальная эффективность"
        ]
    ),
}


def get_package(duration: PackageDuration) -> Package:
    """Get package by duration"""
    return PACKAGES.get(duration)


def get_package_list() -> list[Package]:
    """Get all packages as list"""
    return [
        PACKAGES[PackageDuration.HOURS_5],
        PACKAGES[PackageDuration.DAY_1],
        PACKAGES[PackageDuration.WEEK_1],
        PACKAGES[PackageDuration.MONTH_1],
    ]
