"""Registers plug-in versions by name and builds the ones chosen in settings."""

from collections.abc import Callable
from dataclasses import dataclass

from project.discovery import import_submodules
from project.plugins.interfaces import Approval, Delivery, Source, Storage
from project.settings import Settings, SettingsError

type StorageFactory = Callable[[Settings], Storage]
type ApprovalFactory = Callable[[Settings], Approval]
type DeliveryFactory = Callable[[Settings], Delivery]
type SourceFactory = Callable[[Settings], Source]

STORAGES: dict[str, StorageFactory] = {}
APPROVALS: dict[str, ApprovalFactory] = {}
DELIVERIES: dict[str, DeliveryFactory] = {}
SOURCES: dict[str, SourceFactory] = {}


def register_storage(name: str) -> Callable[[StorageFactory], StorageFactory]:
    """Decorator: register a Storage factory under a name."""

    def decorator(factory: StorageFactory) -> StorageFactory:
        STORAGES[name] = factory
        return factory

    return decorator


def register_approval(name: str) -> Callable[[ApprovalFactory], ApprovalFactory]:
    """Decorator: register an Approval factory under a name."""

    def decorator(factory: ApprovalFactory) -> ApprovalFactory:
        APPROVALS[name] = factory
        return factory

    return decorator


def register_delivery(name: str) -> Callable[[DeliveryFactory], DeliveryFactory]:
    """Decorator: register a Delivery factory under a name."""

    def decorator(factory: DeliveryFactory) -> DeliveryFactory:
        DELIVERIES[name] = factory
        return factory

    return decorator


def register_source(name: str) -> Callable[[SourceFactory], SourceFactory]:
    """Decorator: register a Source factory under a name."""

    def decorator(factory: SourceFactory) -> SourceFactory:
        SOURCES[name] = factory
        return factory

    return decorator


def load_plugins() -> None:
    """Import every plug-in module, so each registers itself."""
    import_submodules("project.plugins")


@dataclass(frozen=True)
class Plugins:
    """The plug-in versions chosen for this run."""

    storage: Storage
    approval: Approval
    delivery: Delivery


def _pick[F](kind: str, wanted: str, options: dict[str, F]) -> F:
    """Return the option named `wanted`, or raise a SettingsError listing the choices."""
    if wanted not in options:
        choices = ", ".join(sorted(options)) or "(none registered)"
        raise SettingsError(f"Unknown {kind} '{wanted}'. Choose from: {choices}")
    return options[wanted]


def build_plugins(settings: Settings) -> Plugins:
    """Build the storage, approval and delivery versions named in the settings."""
    load_plugins()
    return Plugins(
        storage=_pick("storage", settings.storage, STORAGES)(settings),
        approval=_pick("approval", settings.approval, APPROVALS)(settings),
        delivery=_pick("delivery", settings.delivery, DELIVERIES)(settings),
    )
