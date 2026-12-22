"""Named scenes and dashboard metadata."""

from typing import Any

from paperboard.contracts import Scene
from paperboard.scenes.ambient import BreakScene, RestScene
from paperboard.scenes.infrastructure import InfrastructureScene
from paperboard.scenes.media import CustomScene, MessageScene, PhotoScene
from paperboard.scenes.overview import OverviewScene
from paperboard.scenes.tasks import TasksScene


class SceneRegistry:
    def __init__(self) -> None:
        self._scenes: dict[str, Scene] = {}
        self.disabled: set[str] = set()

    def register(self, scene: Scene) -> None:
        if scene.name in self._scenes:
            raise ValueError(f"Duplicate scene: {scene.name}")
        self._scenes[scene.name] = scene

    def get(self, name: str) -> Scene:
        return self._scenes[name]

    def enabled(self, name: str) -> bool:
        return name in self._scenes and name not in self.disabled

    def set_enabled(self, name: str, enabled: bool) -> None:
        self.get(name)
        if enabled:
            self.disabled.discard(name)
        else:
            self.disabled.add(name)

    def metadata(self) -> list[dict[str, Any]]:
        return [
            dict(
                name=name,
                description=getattr(scene, "description", name),
                required_providers=scene.required_providers,
                enabled=self.enabled(name),
            )
            for name, scene in self._scenes.items()
        ]


def create_default_scene_registry() -> SceneRegistry:
    registry = SceneRegistry()
    for scene in (
        OverviewScene(),
        TasksScene(),
        InfrastructureScene(),
        MessageScene(),
        PhotoScene(),
        CustomScene(),
        BreakScene(),
        RestScene(),
    ):
        registry.register(scene)
    return registry
