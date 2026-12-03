from lacis.design.theme_controller import ThemeController


def stop_following_the_system(controller: ThemeController) -> None:
    controller.style_hints.colorSchemeChanged.disconnect(controller.follow_system_colour_scheme)
    controller.system_contrast.stop()
