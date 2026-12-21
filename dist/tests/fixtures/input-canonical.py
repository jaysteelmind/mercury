"""Fresh runtime authority, command parity and descriptor/alarm ownership."""
from pathlib import Path
import sys
source=(Path(sys.argv[1])/'tests/fixtures/input-runtime.py').read_text()
prefix=source.split(' try:\n  r=run();check')[0]
assert prefix!=source
hooks=r'''
 require "$app/packaging/input-request.pl";
 my ($inside,$normalizing,$provenance_call,$helper_calls,$parent_validation)=(0,0,0,0,0);
 my ($command_roster,$command_provenance,$command_error,$current_roster,$current_provenance);
 my ($repeat_first,$repeat_clients);my (@owned,@borrowed,@cleanup);my $prefix_fired=0;my $read_count=0;my $case=$a->{canonical}//'valid';
 my $json=JSON::PP->new->utf8->canonical;
 my $get=sub {open(my $f,'<:raw',$_[0]) or die $!;local $/;return $json->decode(<$f>)};
 my $put=sub {open(my $f,'>:raw',$_[0]) or die $!;print $f $json->encode($_[1]);close($f) or die $!};
 my $probe_cleanup=sub {my ($when)=@_;push @cleanup,{when=>$when,owned_closed=>!(grep {defined(fileno($_))} @owned)?JSON::PP::true:JSON::PP::false,borrowed_open=>!(grep {!defined(fileno($_))} @borrowed)?JSON::PP::true:JSON::PP::false}};
 my $old_own=\&MercuryInputRequest::own;my $old_observe=\&MercuryInputRequest::observe;
 my $old_normalize=\&MercuryTeamModel::normalize;my $old_validate=\&MercuryRoster::validate;
 my $old_provenance=\&MercuryDelivery::provenance;my $old_client=\&MercuryInput::run_client;
 my $old_alarm=\&MercuryInputRuntime::alarm;my $old_qualify=\&MercuryInputRuntime::qualify_issue;
 {no warnings 'redefine';
  *MercuryInputRequest::own=sub {my $h=$old_own->(@_);if($inside) {push @owned,$h;
   if($a->{prefix} && @owned==$a->{prefix}) {$prefix_fired=1;if($a->{redeliver}) {sleep 2}else {$SIG{ALRM}->('ALRM')}}
  }return $h};
  *MercuryInputRequest::observe=sub {my $v=$old_observe->(@_);if($inside) {$read_count++;
   if($case eq 'replace-team' && $_[2] eq 'team.json') {open(my $f,'>:raw',"$a->{collab}/state/new-team") or die $!;print $f $v;close($f);rename("$a->{collab}/state/new-team","$a->{collab}/state/team.json") or die $!}
   if($case eq 'provisional-appears' && $_[2] eq 'roster.provisional.json') {$put->("$a->{collab}/state/roster.provisional.json",{})}
  }return $v};
  *MercuryTeamModel::normalize=sub {$normalizing++;my $v=$old_normalize->(@_);$normalizing--;return $v};
  *MercuryRoster::validate=sub {$parent_validation++ if $inside && !$normalizing && !$provenance_call;return $old_validate->(@_)};
  *MercuryDelivery::provenance=sub {$provenance_call++;my $v=$old_provenance->(@_);$provenance_call--;if($inside) {$current_roster=$json->encode($_[1]);$current_provenance=$json->encode($v)}return $v};
  *MercuryInput::run_client=sub {if($inside && $_[0]{argv}[-1] eq '--compact') {$helper_calls++;die "fixture helper forbidden\n" if $case eq 'helper-trap'}return $old_client->(@_)};
  *MercuryInputRuntime::alarm=sub ($;$) {$probe_cleanup->('restore') if $inside && $prefix_fired && ($_[0]//0)>0;return $old_alarm->(@_)};
  *MercuryInputRuntime::qualify_issue=sub {
   my ($ctx)=@_;@borrowed=@{$ctx}{qw(root state live team lock)};
   my $team=$get->("$a->{collab}/state/team.json");my $workflow=$get->("$a->{collab}/state/workflow.json");
   if($case eq 'history-known') {$team->{history}=[{revision=>2,author=>'operator',action=>'set',phase=>'formed',lead=>'codex',reviewer=>'claude-code'}]}
   elsif($case eq 'string-revision') {$team->{revision}='2'}
   elsif($case eq 'receipts') {my $r=$team->{roster};$r->{roster_revision}=2;$r->{next_incarnation}{right}=3;$r->{receipts}=[{type=>'reservation',change_id=>'change-one',attempt_id=>'change-one/right/2',attempt_kind=>'initial',launch_id=>'l-one',seat=>'right',base_revision=>1,result_revision=>2,base_tuple=>{%{$r->{seats}{right}}},target_tuple=>{participant=>'antigravity',kind=>'antigravity',incarnation=>2}}]}
   elsif($case eq 'history-unknown') {$team->{history}=[{revision=>2,author=>'unknown-person'}]}
   elsif($case eq 'history-scalar') {$team->{history}=['bad']}
   elsif($case eq 'assignment-large') {$team->{assignment_revision}=3}
   elsif($case eq 'team-project') {$team->{project_id}='other'}
   elsif($case eq 'team-phase') {$team->{phase}='bad'}
   elsif($case eq 'implicit-roster') {delete $team->{roster}}
   elsif($case eq 'changed-tuple') {$team->{roster}{next_incarnation}{right}=3;$team->{roster}{seats}{right}{incarnation}=2}
   elsif($case eq 'missing-launch') {$team->{roster}{launches}=['l-other']}
   elsif($case eq 'duplicate-launch') {$team->{roster}{launches}=['l-one','l-one']}
   elsif($case eq 'bad-receipt') {$team->{roster}{receipts}=[{}]}
   elsif($case eq 'workflow-launch') {$workflow->{launch}='l-other'}
   elsif($case eq 'workflow-project') {$workflow->{project_id}='other'}
   $put->("$a->{collab}/state/team.json",$team);$put->("$a->{collab}/state/workflow.json",$workflow);
   if($case eq 'provisional' || $a->{prefix}) {$put->("$a->{collab}/state/roster.provisional.json",{})}
   elsif($case eq 'project-state') {open(my $f,'>:raw',"$a->{collab}/project.md") or die $!;print $f "protocol_version: 1\nrecord: project\nproject_id: fixture\nstate: paused\n\n";close($f)}
   elsif($case eq 'missing-project') {unlink "$a->{collab}/project.md" or die $!}
   elsif($case eq 'team-malformed' || $case eq 'team-duplicate-key') {open(my $f,'>:raw',"$a->{collab}/state/team.json") or die $!;print $f $case eq 'team-malformed' ? '{' : '{"project_id":"fixture","project_id":"fixture"}';close($f)}
   elsif($case eq 'team-link') {rename("$a->{collab}/state/team.json","$a->{collab}/state/team-target") or die $!;symlink('team-target',"$a->{collab}/state/team.json") or die $!}
   elsif($case eq 'team-hardlink') {link("$a->{collab}/state/team.json","$a->{collab}/state/team-link") or die $!}
   elsif($case eq 'team-directory') {unlink "$a->{collab}/state/team.json" or die $!;mkdir "$a->{collab}/state/team.json" or die $!}
   elsif($case eq 'team-oversize') {open(my $f,'>>:raw',"$a->{collab}/state/team.json") or die $!;print $f ' 'x2097153;close($f)}
   if(!$a->{prefix}) {
    eval {my $v=MercuryDelivery::check($outer,$app,$token,'l-one',sub {my $raw=MercuryAdmission::inspect(@_);my $r=MercuryChange::decode($raw);delete $r->{implicit};MercuryRoster::validate($r,$k);$command_roster=$json->encode($r);return $raw});$command_provenance=$json->encode($v);1} or $command_error="$@";
   }
   my $outer_handler=$SIG{ALRM};local $SIG{ALRM}=sub {$probe_cleanup->('redeliver') if $prefix_fired;$outer_handler->(@_)};
   $inside=1;my ($v,$error);eval {
    if($case eq 'repeat-mutated') {
     $repeat_first=$old_qualify->(@_);$repeat_clients=$count;
     my $changed=$get->("$a->{collab}/state/team.json");$changed->{roster}{next_incarnation}{right}=3;$changed->{roster}{seats}{right}{incarnation}=2;$put->("$a->{collab}/state/team.json",$changed);
    }
    $v=$old_qualify->(@_);1
   } or $error=$@;$inside=0;die $error if defined($error);return $v;
  };
 }
'''
needle=' my ($escaped,$observed);'
assert prefix.count(needle)==1
prefix=prefix.replace(needle,hooks+needle)
needle='peer_lock_exists=>'
prefix=prefix.replace(needle,'canonical=>{repeat_first=>$repeat_first,repeat_clients=>$repeat_clients,helper_calls=>$helper_calls,parent_validation=>$parent_validation,command_roster=>$command_roster,command_provenance=>$command_provenance,command_error=>$command_error,current_roster=>$current_roster,current_provenance=>$current_provenance,owned_count=>scalar(@owned),prefix_fired=>$prefix_fired,cleanup=>\\@cleanup,reads=>$read_count},'+needle)
prefix=prefix.replace("  result['locks_free']=locks_free","  assert not r.stderr,r.stderr\n  result['locks_free']=locks_free")
body=r'''
 try:
  valid=['valid','helper-trap','history-known','string-revision','receipts']
  for case in valid:
   r=run(canonical=case);v=r.get('canonical',{})
   check('fresh-canonical-sampled-'+case,sample(r).get('status')=='sampled',r)
   check('no-canonical-helper-'+case,v.get('helper_calls')==0,r)
   check('command-roster-provenance-parity-'+case,not v.get('command_error') and v.get('current_roster') is not None and v.get('current_roster')==v.get('command_roster') and v.get('current_provenance')==v.get('command_provenance'),r)
   check('independent-parent-roster-validation-'+case,v.get('parent_validation')==1,r)
   check('fresh-anchored-reads-'+case,v.get('reads')==5 and v.get('owned_count')==6,r)
   check('canonical-cleanup-'+case,body(r).get('fd_delta')==0 and r['locks_free'] and body(r).get('unchanged'),r)
  for case in ['history-unknown','history-scalar','assignment-large','team-project','team-phase','changed-tuple','missing-launch','duplicate-launch','bad-receipt','workflow-launch','workflow-project','provisional','team-malformed','team-duplicate-key','team-link','team-directory','team-oversize']:
   r=run(canonical=case);v=r.get('canonical',{})
   check('both-paths-refuse-'+case,refused(r) and bool(v.get('command_error')) and r.get('clients')==0,r)
   check('invalid-canonical-cleanup-'+case,body(r).get('fd_delta')==0 and r['locks_free'],r)
  for case in ['implicit-roster','project-state','missing-project','team-hardlink','replace-team','provisional-appears']:
   r=run(canonical=case);check('strict-reader-refuses-'+case,refused(r) and r.get('clients')==0 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  r=run('creating');check('creating-context-refuses',refused(r) and r.get('clients')==0 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  r=run(canonical='repeat-mutated');v=r.get('canonical',{})
  check('fresh-authority-on-second-call',v.get('repeat_first',{}).get('status')=='sampled' and refused(r) and r.get('clients')==v.get('repeat_clients'),r)
  check('second-call-cleanup',body(r).get('fd_delta')==0 and r['locks_free'],r)
  original_root=ROOT;close_app=h/'close-app'
  for directory in ['packaging','bin']:shutil.copytree(ROOT/directory,close_app/directory)
  file=close_app/'packaging/input-runtime.pl';code=file.read_text();needle='!close($h)) {$error//="input-runtime: authority-close-failed'
  if needle in code:
   file.write_text(code.replace(needle,'!(do {close($h);0})) {$error//="input-runtime: authority-close-failed'))
   ROOT=close_app
   try:r=run()
   finally:ROOT=original_root
   check('owned-close-failure-refuses',refused(r) and 'authority-close-failed' in sample(r).get('detail',''),r)
   check('owned-close-failure-cleans',body(r).get('fd_delta')==0 and r['locks_free'],r)
  else:check('owned-close-failure-hook-present',False,{'missing':'owned cleanup'})
  for redeliver in [False,True]:
   for count in range(1,8):
    r=run(prefix=count,redeliver=redeliver,outer=.08 if redeliver else .8);v=r.get('canonical',{});c=v.get('cleanup',[])
    check('descriptor-prefix-fired-'+str((redeliver,count)),v.get('prefix_fired')==1 and v.get('owned_count')==count,r)
    check('descriptor-prefix-alarm-order-'+str((redeliver,count)),len(c)==1 and c[0]['when']==('redeliver' if redeliver else 'restore') and c[0]['owned_closed'] and c[0]['borrowed_open'],r)
    check('descriptor-prefix-no-native-or-leak-'+str((redeliver,count)),r.get('clients')==0 and body(r).get('fd_delta')==0 and r['locks_free'],r)
  print(f'{passed} passed; {failed} failed')
 finally:tm('kill-server')
sys.exit(1 if failed else 0)
'''
exec(compile(prefix+body,__file__,'exec'))
