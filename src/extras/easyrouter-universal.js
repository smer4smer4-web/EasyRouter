'use strict';
'require view';
return view.extend({
 render: function() {
  window.location.replace('/easy/');
  return E('a', {href:'/easy/'}, 'EasyRouter');
 },
 handleSave: null, handleSaveApply: null, handleReset: null
});
