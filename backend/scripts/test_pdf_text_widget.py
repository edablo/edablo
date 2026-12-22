#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1332: the record PDF prints a Text widget the way the screen renders it.

This guards a CONTRACT that already drifted once: `_render_text` read only the
description slot, so a widget whose copy lived in `config.title` printed as
nothing at all, and `config.align` was dropped for every widget. The show/hide
rules below are copied from widgets/Text/index.jsx + WidgetHeader.jsx -- if the
screen changes them, this test should be updated in the same commit, which is
the point of having it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.pdf_common import _render_text   # noqa: E402  (defined here since T1332;
# pdf_render only re-exports it, and that re-export is fair game for the T1301 shrink)


def W(**cfg):
    return {'type': 'text', 'config': cfg}


class TextWidgetPrint(unittest.TestCase):
    def test_title_only_widget_is_not_dropped(self):
        # The regression itself: title set, description empty -> used to print ''.
        out = _render_text(W(title='WNIOSEK O URLOP WYPOCZYNKOWY', description='', headingSize='lg', align='center'))
        self.assertIn('WNIOSEK O URLOP WYPOCZYNKOWY', out)
        self.assertIn('a-center', out)

    def test_title_and_description_both_print(self):
        out = _render_text(W(title='-------------------', description='Podpis pracownika', headingSize='sm', align='center'))
        self.assertIn('-------------------', out)
        self.assertIn('Podpis pracownika', out)

    def test_title_mode_off_keeps_the_title_off_paper(self):
        # Layout 868 really carries this: title='Heading', titleMode='off'.
        # Printing it would put a word on paper that is not on screen.
        out = _render_text(W(title='Heading', titleMode='off', description='Body copy', align='left'))
        self.assertNotIn('Heading', out)
        self.assertIn('Body copy', out)

    def test_tooltip_modes_print_nothing(self):
        # Paper has no hover, so a tooltip cannot exist there.
        self.assertNotIn('Hidden', _render_text(W(title='Hidden', titleMode='tooltip')))
        self.assertNotIn('Hidden', _render_text(W(description='Hidden', descriptionMode='tooltip')))

    def test_description_mode_off_hides_copy(self):
        self.assertEqual('', _render_text(W(description='Not on screen', descriptionMode='off')))

    def test_alignment_reaches_the_markup(self):
        for align, cls in (('left', 'a-left'), ('center', 'a-center'), ('right', 'a-right')):
            self.assertIn(cls, _render_text(W(description='x', align=align)))
        # An unknown value falls back to left rather than emitting a junk class.
        self.assertIn('a-left', _render_text(W(description='x', align='justify')))

    def test_empty_widget_still_renders_nothing(self):
        self.assertEqual('', _render_text(W()))
        self.assertEqual('', _render_text(W(title='', description='')))

    def test_heading_size_ladder_is_monotonic(self):
        sizes = []
        for k in ('sm', 'md', 'lg', 'xl'):
            out = _render_text(W(title='T', headingSize=k))
            sizes.append(int(out.split('font-size:')[1].split('px')[0]))
        self.assertEqual(sizes, sorted(sizes))
        self.assertEqual(len(set(sizes)), 4)


if __name__ == '__main__':
    unittest.main()
