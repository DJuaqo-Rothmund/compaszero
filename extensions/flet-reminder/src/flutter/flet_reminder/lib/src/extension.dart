import 'package:flet/flet.dart';

import 'reminder.dart';

class Extension extends FletExtension {
  @override
  FletService? createService(Control control) {
    switch (control.type) {
      case "Reminder":
        return ReminderService(control: control);
      default:
        return null;
    }
  }
}
