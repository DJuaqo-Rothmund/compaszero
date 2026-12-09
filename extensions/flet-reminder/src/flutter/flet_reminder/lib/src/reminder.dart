import 'package:flet/flet.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';

class ReminderService extends FletService {
  ReminderService({required super.control});

  static const _channel = MethodChannel("compaszero/reminder");

  @override
  void init() {
    super.init();
    control.addInvokeMethodListener(_invokeMethod);
  }

  Future<dynamic> _invokeMethod(String name, dynamic args) async {
    debugPrint("Reminder.$name");
    if (defaultTargetPlatform != TargetPlatform.android || kIsWeb) {
      return name == "enabled" || name == "request_permission" || name == "open_app" ? false : null;
    }
    switch (name) {
      case "request_permission":
      case "enabled":
      case "cancel_all":
        return await _channel.invokeMethod(name);
      case "open_app":
        return await _channel.invokeMethod("open_app", {"package": args["package"]});
      case "schedule":
        return await _channel.invokeMethod("schedule", {"items": args["items"]});
      default:
        throw Exception("Unknown Reminder method: $name");
    }
  }

  @override
  void dispose() {
    control.removeInvokeMethodListener(_invokeMethod);
    super.dispose();
  }
}
