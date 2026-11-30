#!/usr/bin/python3

import datetime
import os
import pickle

from ..config import pickle_file

class PickleIt:
    """ this is a class to pickle data to a file and unpickle it"""

    def __init__(self, log_app, *args, **kwargs):
        self.log_app = log_app
        super().__init__(*args, **kwargs)

    def var_save(self, selfie):
        """ write to a temporary file first and swap it in, so a power cut never leaves half a file behind """
        tmp_file = f"{pickle_file}.tmp"
        with open(tmp_file, "wb") as f:
            pickle.dump(selfie.data, f, pickle.HIGHEST_PROTOCOL)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, pickle_file)

    def var_restore(self, selfie):
        """This script manages the pickle load from a file"""
        if os.path.exists(pickle_file):
            try:
                with open(pickle_file, "rb") as f:
                    selfie.data = pickle.load(f)
                self.log_app.add(f"{pickle_file} loaded")
            except Exception as e:
                # keep the unreadable file for inspection, the next save would overwrite it
                kept = f"{pickle_file}.unreadable-{datetime.datetime.now():%Y%m%d-%H%M%S}"
                os.replace(pickle_file, kept)
                self.log_app.add(f"!! err_pickle_load {pickle_file} {e}, kept as {kept}, started from zero", tpe="error")
        else:
            self.log_app.add(f"{pickle_file} not found, started from zero", tpe="error")
            self.var_save(selfie)


