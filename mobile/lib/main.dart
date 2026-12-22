import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart' show SemanticsBinding;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'app/app.dart';
import 'app/bootstrap.dart';

void main() async {
  await bootstrap();
  runApp(
    const ProviderScope(
      child: MaatramApp(),
    ),
  );
  if (kIsWeb) {
    SemanticsBinding.instance.ensureSemantics();
  }
}
