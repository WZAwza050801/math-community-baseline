import 'dart:io';

import 'package:community_app/report_store.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('pending report survives a new store instance and is isolated by account and server', () async {
    final dir = await Directory.systemTemp.createTemp('community-report-test-');
    addTearDown(() => dir.delete(recursive: true));
    final first = ReportStore(directory: () async => dir);
    final body = <String, dynamic>{
      'topicId': 102, 'postNumber': 3, 'ruleCode': 'spam',
      'note': '仅本人举报说明', 'intentId': 'report-test-1',
    };
    await first.save('https://one.example', 'user-a', 102, 3, body);
    final reopened = ReportStore(directory: () async => dir);
    expect(await reopened.load('https://one.example', 'user-a', 102, 3), body);
    expect(await reopened.load('https://one.example', 'user-b', 102, 3), isNull);
    expect(await reopened.load('https://two.example', 'user-a', 102, 3), isNull);
    expect(await reopened.load('https://one.example', 'user-a', 102, 4), isNull);
    await reopened.clearIfMatches('https://one.example', 'user-a', 102, 3, 'other');
    expect(await reopened.load('https://one.example', 'user-a', 102, 3), body);
    await reopened.clearIfMatches('https://one.example', 'user-a', 102, 3, 'report-test-1');
    expect(await reopened.load('https://one.example', 'user-a', 102, 3), isNull);
  });

  test('a damaged pending record is rejected instead of treated as a new report', () async {
    final dir = await Directory.systemTemp.createTemp('community-report-corrupt-');
    addTearDown(() => dir.delete(recursive: true));
    final store = ReportStore(directory: () async => dir);
    await store.save('https://one.example', 'user-a', 102, 3, {
      'topicId': 102, 'postNumber': 3, 'ruleCode': 'spam', 'note': '合成说明', 'intentId': 'test-1',
    });
    final file = await Directory('${dir.path}${Platform.pathSeparator}pending-reports').list().single as File;
    await file.writeAsString('{');
    await expectLater(store.load('https://one.example', 'user-a', 102, 3), throwsFormatException);
    final oldFingerprint = await store.fingerprint('https://one.example', 'user-a', 102, 3);
    await file.writeAsString('{changed');
    expect(await store.discardIfFingerprint('https://one.example', 'user-a', 102, 3, oldFingerprint!), isFalse);
    expect(await file.exists(), isTrue);
    final current = await store.fingerprint('https://one.example', 'user-a', 102, 3);
    expect(await store.discardIfFingerprint('https://one.example', 'user-a', 102, 3, current!), isTrue);
    expect(await file.exists(), isFalse);
  });
}
