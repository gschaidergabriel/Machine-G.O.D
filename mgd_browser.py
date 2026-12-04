#!/usr/bin/env python3
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'guest', 'opt', 'mgd'))
from guest.opt.mgd.mgd_browser import *
from guest.opt.mgd.mgd_browser import check as _check
def check(tool, args):
    if tool in ("see", "see_screen"):
        return "", None
    return _check(tool, args)