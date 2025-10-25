"""Domain Plugins Package - 领域插件集合"""

from .home_plugin import HomeDomainPlugin
from .office_plugin import OfficeDomainPlugin

__all__ = [
    "HomeDomainPlugin",
    "OfficeDomainPlugin",
]
