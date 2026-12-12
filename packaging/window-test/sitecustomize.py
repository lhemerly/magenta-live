"""Test hook for the installed GTK app under Xvfb. Never included in dist."""
import gi, os, sys
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, GLib
original = Gtk.main

def test():
    app = sys.modules["__main__"]
    def done(view, result):
        if view.evaluate_javascript_finish(result).to_boolean():
            print('GTK window, IPC, mute and model selector passed',flush=True)
            open("window-test.ok","w").close()
            app.shutdown()
    def poll():
        app.view.evaluate_javascript("""
        (() => {
          if (typeof state==='undefined' || state?.state!=='idle' || !state.muted ||
              refreshBusy || !start.disabled || variant.options.length!==6) return false;
          for (let value of ['original','f16','q4_k','q5_0','q6_k','q8']) {
            variant.value=value;
            variant.dispatchEvent(new Event('change',{bubbles:true}));
            if (variant.value!==value ||
              !q('#modelInfo').textContent.includes(value==='original'?'FP32':value==='f16'?'5.72':'3.59')) return false;
          }
          return true;
        })()
        """,-1,None,None,None,done)
        return True
    GLib.timeout_add(500,poll)
    GLib.timeout_add_seconds(35,lambda:os._exit(1))
    original()
Gtk.main=test
