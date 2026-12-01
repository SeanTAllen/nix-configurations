PANEL_WIDTH = 1103
ROUNDING = 2  # Zoom rounds X11 window sizes to three-pixel increments.


class PanelCycle:
    def __init__(self, width, height, minimum):
        self.width = width
        self.height = height
        self.closed_minimum = minimum
        self.open = False
        self.awaiting_restore = False
        self.first_change = None
        self.valid = True

    def observe(self, width, height, minimum, now):
        if not self.valid or height != self.height:
            self.valid = False
            return False

        delta = -PANEL_WIDTH if self.open else PANEL_WIDTH
        previous_minimum = self.closed_minimum + (PANEL_WIDTH if self.open else 0)
        expected_minimum = previous_minimum + delta
        if self.awaiting_restore:
            if width == self.width:
                self.awaiting_restore = False
            else:
                if abs(width - (self.width - delta)) > ROUNDING or minimum != previous_minimum:
                    self.valid = False
                return False

        if width == self.width and minimum == previous_minimum:
            self.first_change = None
            return False
        geometry_changed = abs(width - self.width - delta) <= ROUNDING
        hints_changed = minimum == expected_minimum
        if ((not geometry_changed and width != self.width)
                or (not hints_changed and minimum != previous_minimum)):
            self.valid = False
            return False
        if self.first_change is None:
            self.first_change = now
        if now - self.first_change > 1:
            self.valid = False
            return False
        if geometry_changed and hints_changed:
            self.open = not self.open
            self.awaiting_restore = True
            self.first_change = None
            return True
        return False
