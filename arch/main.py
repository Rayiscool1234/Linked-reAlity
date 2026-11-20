import pygame

# pygame setup
pygame.init()
screen = pygame.display.set_mode((1280, 720), pygame.SCALED)
clock = pygame.time.Clock()
main_menu_surface = pygame.image.load("Assets\\Menus\\Main_Menu.png")
default_menu_surface = pygame.image.load("Assets\\Menus\\Default Menu.png")
running = True
dt = 0
normal_color = (255, 255, 255)
highlight_color = (255, 255, 0)
bg_color = (0, 0, 0)
state = "menu"  # later: "lobby", "playing", ...

# Load Undertale Font from Fonts folder
font = pygame.font.Font("Fonts\\8bitoperator_jve.ttf", size=32)
# Important global variables for menu state
join_menu_pos = (220, 360)
host_menu_pos = (220, 450)
settings_menu_pos = (220, 540)
quit_menu_pos = (220, 630)

# re-usable class for buttons.
class Button:
    def __init__(self, text, font_obj, center, callback,
                 text_color=(255, 255, 255),
                 hover_color=(255, 255, 0),
                 padding=10):

        self.text = text
        self.font = font_obj
        self.callback = callback

        self.text_color = text_color
        self.hover_color = hover_color
        self.padding = padding

        self.text_surface = font_obj.render(text, True, text_color)
        self.text_rect = self.text_surface.get_rect(center=center)

        # Invisible button rect (slightly bigger than text)
        self.rect = self.text_rect.inflate(padding * 2, padding * 2)

        self.hovered = False

    def update(self, pos):
        self.hovered = self.rect.collidepoint(pos)

    def draw(self, surface):
        color = self.hover_color if self.hovered else self.text_color
        self.text_surface = self.font.render(self.text, True, color)
        # Recalculate text_rect to keep it in sync with the rendered text_surface
        self.text_rect = self.text_surface.get_rect(center=self.text_rect.center)
        self.rect = self.text_rect.inflate(self.padding * 2, self.padding * 2)

        # Optional hover background
        if self.hovered:
            pygame.draw.rect(
                surface,
                (70, 70, 70),
                self.rect,
                border_radius=6
            )

        surface.blit(self.text_surface, self.text_rect)

    def handle_event(self, evt):
        if (evt.type == pygame.MOUSEBUTTONDOWN
                and evt.button == 1
                and self.rect.collidepoint(evt.pos)):
            self.callback()

    def set_center(self, center):
        # Recompute text rect and collision rect when center changes
        self.text_rect = self.text_surface.get_rect(center=center)
        self.rect = self.text_rect.inflate(self.padding * 2, self.padding * 2)

# Menu overlay and buttons
class Menu:
    def __init__(self, background_surface, target_screen, scale_ratio=0.5):
        self.screen = target_screen
        self.background_source = background_surface
        self.scale_ratio = scale_ratio
        self.visible = False
        self.buttons = []
        self.bg_surface = None
        self.bg_rect = None
        self.update_background()

    def update_background(self):
        src_w, src_h = self.background_source.get_size()
        max_w = int(self.screen.get_width() * self.scale_ratio)
        max_h = int(self.screen.get_height() * self.scale_ratio)
        scale = min(max_w / src_w, max_h / src_h)
        self.bg_surface = pygame.transform.smoothscale(
            self.background_source,
            (int(src_w * scale), int(src_h * scale))
        )
        self.bg_rect = self.bg_surface.get_rect(center=self.screen.get_rect().center)

    def add_button(self, btn, offset=(0, 0)):
        self.buttons.append((btn, offset))
        self.reposition_buttons()

    def reposition_buttons(self):
        for btn, offset in self.buttons:
            center = (self.bg_rect.centerx + offset[0], self.bg_rect.centery + offset[1])
            btn.set_center(center)

    def update(self, pos):
        if not self.visible:
            return
        for btn, _ in self.buttons:
            btn.update(pos)

    def draw(self, sfe):
        if not self.visible:
            return
        sfe.blit(self.bg_surface, self.bg_rect)
        for btn, _ in self.buttons:
            btn.draw(sfe)

    def handle_event(self, evt):
        if not self.visible:
            return
        for btn, _ in self.buttons:
            btn.handle_event(evt)

    def toggle(self):
        self.visible = not self.visible

# Can be used for pause menu
# pause_menu = Menu(default_menu_surface, screen, scale_ratio=0.5)

# --- Quit ---
def quit_game():
    # Posting QUIT lets the main loop shut down the normal way (no global needed)
    pygame.event.post(pygame.event.Event(pygame.QUIT))


# --- Main-screen buttons ---
join_main_button = Button("* Join", font, center=join_menu_pos,
                          callback=lambda: open_menu(join_menu))
host_main_button = Button("* Host", font, center=host_menu_pos,
                          callback=lambda: open_menu(host_menu))
settings_main_button = Button("* Settings", font, center=settings_menu_pos,
                              callback=lambda: open_menu(settings_menu))
quit_main_button = Button("* Quit", font, center=quit_menu_pos,
                          callback=quit_game)
main_buttons = [join_main_button, host_main_button,
                settings_main_button, quit_main_button]

# --- Submenus ---
join_menu = Menu(default_menu_surface, screen, scale_ratio=0.5)
host_menu = Menu(default_menu_surface, screen, scale_ratio=0.5)
settings_menu = Menu(default_menu_surface, screen, scale_ratio=0.5)
submenus = [join_menu, host_menu, settings_menu]


def any_submenu_open():
    return any(m.visible for m in submenus)


def open_menu(menu_to_open):
    close_menu()
    menu_to_open.visible = True


def close_menu():
    for m in submenus:
        m.visible = False
        for b, _ in m.buttons:
            b.hovered = False


def toggle_fullscreen():
    pygame.display.toggle_fullscreen()
    fullscreen_button.text = f"Fullscreen: {'On' if pygame.display.is_fullscreen() else 'Off'}"


# Join menu
join_menu.add_button(Button("Join Session", font, center=(0, 0),
                            callback=lambda: print("Join session logic here")),
                     offset=(0, -40))
join_menu.add_button(Button("Back", font, center=(0, 0), callback=close_menu),
                     offset=(0, 40))

# Host menu
host_menu.add_button(Button("Host Session", font, center=(0, 0),
                            callback=lambda: print("Host session logic here")),
                     offset=(0, -40))
host_menu.add_button(Button("Back", font, center=(0, 0), callback=close_menu),
                     offset=(0, 40))

# Settings menu
fullscreen_button = Button("Fullscreen: Off", font, center=(0, 0),
                           callback=toggle_fullscreen)
settings_menu.add_button(fullscreen_button, offset=(0, -40))
settings_menu.add_button(Button("Back", font, center=(0, 0), callback=close_menu),
                         offset=(0, 40))


def handle_menu_event(evt):
    if evt.type == pygame.KEYDOWN and evt.key == pygame.K_ESCAPE:
        close_menu()
        return

    if any_submenu_open():
        for m in submenus:
            m.handle_event(evt)
    else:
        for b in main_buttons:
            b.handle_event(evt)

while running:
    mouse_pos = pygame.mouse.get_pos()

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
            continue

        if state == "menu":
            handle_menu_event(event)
        # elif state == "playing": ... goes here later

    screen.fill("black")

    if state == "menu":
        for button in main_buttons:
            button.update(mouse_pos)
        for submenu in submenus:
            submenu.update(mouse_pos)

        screen.blit(main_menu_surface, (0, 0))

        if not any_submenu_open():
            for button in main_buttons:
                button.draw(screen)

        for submenu in submenus:
            submenu.draw(screen)

    pygame.display.flip()
    dt = clock.tick(60) / 1000# cap at 60 FPS; dt is seconds since last frame
        
pygame.quit()