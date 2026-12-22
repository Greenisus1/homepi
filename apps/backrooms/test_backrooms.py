import unittest

import backrooms


class MapTests(unittest.TestCase):
    def test_spawn_and_exit_are_open(self):
        grid, spawn, exit_pos = backrooms.generate_map(7)
        self.assertFalse(backrooms.blocked(grid, spawn[0], spawn[1]))
        self.assertEqual(grid[int(exit_pos[1])][int(exit_pos[0])], 2)

    def test_ray_hits_a_wall(self):
        grid, spawn, _ = backrooms.generate_map(7)
        dist, cell = backrooms.cast_ray(grid, spawn[0], spawn[1], 0.0)
        self.assertGreater(dist, 0)
        self.assertIn(cell, (1, 2))


class RenderTests(unittest.TestCase):
    def test_frame_uses_two_pixels_per_row(self):
        game = backrooms.Game(3)
        buf = backrooms.render(game, 40, 12)
        self.assertEqual(len(buf), 24)
        self.assertEqual(len(buf[0]), 40)
        text = backrooms.frame_text(buf)
        self.assertEqual(text.count('\n'), 11)
        self.assertIn('▀', text)

    def test_snapshot_command(self):
        self.assertEqual(backrooms.main(['--snapshot', '--seed', '3', '--width', '20', '--height', '8']), 0)


if __name__ == '__main__':
    unittest.main()
