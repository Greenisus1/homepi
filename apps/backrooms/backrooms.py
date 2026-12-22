#!/usr/bin/env python3
"""Backrooms: a first-person terminal game.

Walk the yellow rooms, keep away from the thing in the halls, and find the exit.
The view uses the whole terminal. Each character cell draws two pixels, which is
as sharp as a terminal can get. It is not a 4K display.
"""
import argparse
import curses
import math
import os
import random
import sys
import time

MAP_W = 32
MAP_H = 24
MOVE_SPEED = 3.2
TURN_SPEED = 2.4
CATCH_DIST = 0.85


def generate_map(seed=None):
    rng = random.Random(seed)
    grid = [[1 for _ in range(MAP_W)] for _ in range(MAP_H)]
    rooms = []
    for _ in range(18):
        rw = rng.randint(3, 7)
        rh = rng.randint(3, 6)
        rx = rng.randint(1, MAP_W - rw - 2)
        ry = rng.randint(1, MAP_H - rh - 2)
        for y in range(ry, ry + rh):
            for x in range(rx, rx + rw):
                grid[y][x] = 0
        rooms.append((rx + rw // 2, ry + rh // 2))
    for i in range(1, len(rooms)):
        x1, y1 = rooms[i - 1]
        x2, y2 = rooms[i]
        x, y = x1, y1
        while x != x2:
            grid[y][x] = 0
            x += 1 if x2 > x else -1
        while y != y2:
            grid[y][x] = 0
            y += 1 if y2 > y else -1
        grid[y2][x2] = 0
    # A few pillars so the rooms feel wrong.
    for _ in range(10):
        x = rng.randint(2, MAP_W - 3)
        y = rng.randint(2, MAP_H - 3)
        if grid[y][x] == 0:
            grid[y][x] = 1
    sx, sy = rooms[0]
    ex, ey = rooms[-1]
    grid[sy][sx] = 0
    grid[ey][ex] = 2
    return grid, (sx + 0.5, sy + 0.5), (ex + 0.5, ey + 0.5)


def blocked(grid, x, y):
    ix, iy = int(x), int(y)
    if ix < 0 or iy < 0 or ix >= MAP_W or iy >= MAP_H:
        return True
    return grid[iy][ix] == 1


def cast_ray(grid, px, py, angle):
    sin_a = math.sin(angle)
    cos_a = math.cos(angle)
    dist = 0.0
    while dist < 24:
        dist += 0.03
        x = px + cos_a * dist
        y = py + sin_a * dist
        ix, iy = int(x), int(y)
        if ix < 0 or iy < 0 or ix >= MAP_W or iy >= MAP_H:
            return dist, 1
        cell = grid[iy][ix]
        if cell:
            return dist, cell
    return 24.0, 1


def shade(rgb, dist, flicker):
    fade = max(0.18, 1.0 - dist / 16.0) * flicker
    return tuple(max(0, min(255, int(c * fade))) for c in rgb)


def wall_color(cell, dist, side_hit, flicker):
    if cell == 2:
        base = (40, 36, 28)
    elif side_hit:
        base = (168, 148, 58)
    else:
        base = (206, 184, 78)
    return shade(base, dist, flicker)


class Game:
    def __init__(self, seed=None):
        self.seed = seed if seed is not None else random.randrange(1 << 30)
        self.grid, spawn, self.exit = generate_map(self.seed)
        self.x, self.y = spawn
        self.angle = 0.0
        self.entity = [self.exit[0], self.exit[1]]
        self.caught = False
        self.won = False
        self.t0 = time.time()

    def step_entity(self, dt):
        dx = self.x - self.entity[0]
        dy = self.y - self.entity[1]
        dist = math.hypot(dx, dy) or 1.0
        # It drifts, then closes in when you linger.
        speed = 0.55 + min(0.8, (time.time() - self.t0) / 90.0)
        nx = self.entity[0] + dx / dist * speed * dt
        ny = self.entity[1] + dy / dist * speed * dt
        if not blocked(self.grid, nx, self.entity[1]):
            self.entity[0] = nx
        if not blocked(self.grid, self.entity[0], ny):
            self.entity[1] = ny
        if dist < CATCH_DIST:
            self.caught = True

    def try_move(self, forward, strafe):
        nx = self.x + math.cos(self.angle) * forward + math.cos(self.angle + math.pi / 2) * strafe
        ny = self.y + math.sin(self.angle) * forward + math.sin(self.angle + math.pi / 2) * strafe
        if not blocked(self.grid, nx, self.y):
            self.x = nx
        if not blocked(self.grid, self.x, ny):
            self.y = ny
        if math.hypot(self.x - self.exit[0], self.y - self.exit[1]) < 0.7:
            self.won = True


def render(game, width, height):
    """Return a pixel buffer height*2 rows by width columns."""
    pix_h = max(2, height * 2)
    pix_w = max(2, width)
    flicker = 0.92 + 0.08 * math.sin(time.time() * 9.0)
    buf = [[(0, 0, 0) for _ in range(pix_w)] for _ in range(pix_h)]
    horizon = pix_h // 2
    for col in range(pix_w):
        cam = (col / pix_w) * 2.0 - 1.0
        ray = game.angle + cam * 0.66
        dist, cell = cast_ray(game.grid, game.x, game.y, ray)
        dist *= math.cos(ray - game.angle)
        wall_h = min(pix_h, int(pix_h / max(dist, 0.15)))
        top = max(0, horizon - wall_h // 2)
        bot = min(pix_h - 1, horizon + wall_h // 2)
        side = int((game.x + math.cos(ray) * dist) * 3) % 2 == 0
        color = wall_color(cell, dist, side, flicker)
        for row in range(pix_h):
            if row < top:
                ceil_d = (horizon - row) / max(1, horizon)
                buf[row][col] = shade((214, 206, 168), 8 * ceil_d, flicker)
            elif row > bot:
                floor_d = (row - horizon) / max(1, pix_h - horizon)
                carpet = (78, 70, 40) if (col + row) % 7 else (70, 62, 36)
                buf[row][col] = shade(carpet, 7 * floor_d, flicker)
            else:
                buf[row][col] = color
    # The thing, drawn as a dark shape if it is in front of you.
    dx = game.entity[0] - game.x
    dy = game.entity[1] - game.y
    dist = math.hypot(dx, dy)
    rel = math.atan2(dy, dx) - game.angle
    while rel > math.pi:
        rel -= 2 * math.pi
    while rel < -math.pi:
        rel += 2 * math.pi
    if dist > 0.2 and abs(rel) < 0.7:
        wall_dist, _ = cast_ray(game.grid, game.x, game.y, game.angle + rel)
        if dist < wall_dist:
            cx = int((rel / 0.66) * 0.5 * pix_w + pix_w / 2)
            eh = min(pix_h - 2, int(pix_h / dist * 0.7))
            ew = max(1, eh // 4)
            for row in range(horizon - eh // 3, min(pix_h, horizon + eh // 2)):
                for col in range(cx - ew, cx + ew + 1):
                    if 0 <= col < pix_w and 0 <= row < pix_h:
                        buf[row][col] = shade((18, 16, 14), dist, 1.0)
    return buf


def frame_text(buf):
    """Pack two pixel rows into one terminal row with a half block."""
    lines = []
    for row in range(0, len(buf) - 1, 2):
        parts = []
        for col in range(len(buf[row])):
            tr, tg, tb = buf[row][col]
            br, bg, bb = buf[row + 1][col]
            parts.append('\x1b[38;2;%d;%d;%dm\x1b[48;2;%d;%d;%dm▀' % (tr, tg, tb, br, bg, bb))
        parts.append('\x1b[0m')
        lines.append(''.join(parts))
    return '\n'.join(lines)


def snapshot(seed, width, height):
    game = Game(seed)
    return frame_text(render(game, width, height))


def play(stdscr, seed):
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.keypad(True)
    game = Game(seed)
    last = time.time()
    while True:
        now = time.time()
        dt = min(0.05, now - last)
        last = now
        key = stdscr.getch()
        forward = strafe = 0.0
        if key in (ord('q'), ord('Q')):
            return
        if key in (ord('w'), ord('W'), curses.KEY_UP):
            forward += MOVE_SPEED * dt
        if key in (ord('s'), ord('S'), curses.KEY_DOWN):
            forward -= MOVE_SPEED * dt
        if key in (ord('a'), ord('A')):
            strafe -= MOVE_SPEED * dt
        if key in (ord('d'), ord('D')):
            strafe += MOVE_SPEED * dt
        if key in (curses.KEY_LEFT,):
            game.angle -= TURN_SPEED * dt * 3
        if key in (curses.KEY_RIGHT,):
            game.angle += TURN_SPEED * dt * 3
        if key == ord('r'):
            game = Game(seed)
        game.try_move(forward, strafe)
        game.step_entity(dt)
        rows, cols = stdscr.getmaxyx()
        view_h = max(8, rows - 2)
        buf = render(game, max(20, cols - 1), view_h)
        text = frame_text(buf)
        # curses cannot print raw truecolor easily, so draw through the terminal.
        sys.stdout.write('\x1b[H' + text)
        status = 'WASD move  arrows turn  R restart  Q quit'
        if game.caught:
            status = 'It found you. R to restart, Q to quit.'
        elif game.won:
            status = 'You found a way out. R to wander again, Q to quit.'
        sys.stdout.write('\x1b[%d;1H\x1b[0m\x1b[2K%s' % (rows, status[:cols - 1]))
        sys.stdout.flush()
        if game.caught or game.won:
            # Freeze until restart or quit.
            stdscr.nodelay(False)
            while True:
                k = stdscr.getch()
                if k in (ord('q'), ord('Q')):
                    return
                if k in (ord('r'), ord('R')):
                    game = Game(None)
                    stdscr.nodelay(True)
                    last = time.time()
                    break
        time.sleep(0.02)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Backrooms in the terminal.')
    parser.add_argument('--seed', type=int, default=None)
    parser.add_argument('--snapshot', action='store_true', help='print one frame and exit')
    parser.add_argument('--width', type=int, default=80)
    parser.add_argument('--height', type=int, default=24)
    args = parser.parse_args(argv)
    if args.snapshot:
        sys.stdout.write(snapshot(args.seed or 1, args.width, args.height))
        sys.stdout.write('\n')
        return 0
    if not sys.stdin.isatty():
        print('Run this in a terminal: python3 apps/backrooms/backrooms.py')
        return 1
    curses.wrapper(lambda scr: play(scr, args.seed))
    sys.stdout.write('\x1b[0m\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
