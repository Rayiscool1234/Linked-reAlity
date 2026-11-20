import pygame
pygame.init()

screen = pygame.display.set_mode((600, 400))
clock = pygame.time.Clock()

font = pygame.font.SysFont(None, 48)

TEXT = "Hover me"
normal_color = (255, 255, 255)
highlight_color = (255, 255, 0)
bg_color = (30, 30, 30)

# Initial render
text_surface = font.render(TEXT, True, normal_color)
text_rect = text_surface.get_rect(center=(300, 200))

# Invisible button (same size as text)
button_rect = text_rect.copy()

running = True
while running:
    screen.fill(bg_color)
    mouse_pos = pygame.mouse.get_pos()

    hovered = button_rect.collidepoint(mouse_pos)

    # Highlight logic
    color = highlight_color if hovered else normal_color
    text_surface = font.render(TEXT, True, color)

    # Optional background highlight box
    if hovered:
        pygame.draw.rect(
            screen,
            (80, 80, 80),
            button_rect.inflate(10, 10),
            border_radius=6
        )

    screen.blit(text_surface, text_rect)

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        if event.type == pygame.MOUSEBUTTONDOWN and hovered:
            print("Button clicked!")

    pygame.display.flip()
    clock.tick(60)

pygame.quit()
