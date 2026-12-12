import gi,json,signal,sys,threading,urllib.parse
gi.require_version('Gtk','3.0')
gi.require_version('WebKit2','4.1')
from gi.repository import Gtk,WebKit2,GLib
from controls import Live,ROOT,DIR,params
live=Live(ROOT)
window=Gtk.Window(title='Magenta Live')
window.set_default_size(1080,870)
view=WebKit2.WebView.new_with_context(WebKit2.WebContext.new_ephemeral())
view.get_settings().set_enable_developer_extras(False)
view.connect('context-menu',lambda *args:True)
manager=view.get_user_content_manager()
closed=False
def close(*args):
 global closed
 if closed:return True
 if live.status()['state'] in ('starting','running','stopping'):
  dlg=Gtk.MessageDialog(transient_for=window,modal=True,message_type=Gtk.MessageType.QUESTION,text='Stop the session and close Magenta Live?')
  dlg.format_secondary_text('Closing releases your input, output and GPU model.')
  dlg.add_button('Keep playing',Gtk.ResponseType.CANCEL)
  dlg.add_button('Stop and close',Gtk.ResponseType.OK)
  dlg.set_default_response(Gtk.ResponseType.CANCEL)
  answer=dlg.run();dlg.destroy()
  if answer!=Gtk.ResponseType.OK:return True
 shutdown()
 return True
def shutdown(*args):
 global closed
 if not closed:
  closed=True
  try: live.stop()
  finally: Gtk.main_quit()
 return False
def js(code):
 if not closed:view.evaluate_javascript(code,-1,None,None,None,None,None)
def message(_,msg):
 i,path=json.loads(msg.get_js_value().to_string())
 action,_,query=path.partition('?')
 error=None;data=None
 try:
  if action=='/api/devices':
   from gpu import cards
   data=dict(**live.devices(),cards=cards(ROOT),platform='linux',models={k:(ROOT/'models'/m['name']).is_file() for k,m in json.loads((ROOT/'models.json').read_text()).items() if k in ('q8','f16','original')})
  elif action=='/api/live/status':pass
  elif action=='/api/live/start':live.start(*params(query))
  elif action=='/api/live/stop':live.stop()
  elif action=='/api/live/mute':live.mute(query!='muted=0')
  elif action=='/api/live/level':live.level(float(urllib.parse.parse_qs(query)['level'][0]))
  else:raise ValueError('Unknown action')
  if data is None:data=live.status()
 except Exception as e:error=str(e)
 js('complete('+json.dumps(i)+','+json.dumps(data)+','+json.dumps(error)+')')
manager.register_script_message_handler('desktop')
manager.connect('script-message-received::desktop',message)
view.connect('web-process-terminated',shutdown)
window.connect('delete-event',close)
window.add(view)
for sig in (signal.SIGTERM,signal.SIGINT):GLib.unix_signal_add(GLib.PRIORITY_DEFAULT,sig,shutdown)
view.load_html((DIR/'panel.html').read_text(),None)
window.show_all()
try:Gtk.main()
finally:live.stop()
