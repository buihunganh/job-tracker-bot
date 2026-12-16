begin;

create extension if not exists pg_cron;
create extension if not exists http with schema extensions;

do $$
begin
  if not exists (select from vault.secrets where name = 'job_tracker_github_token') then
    raise exception 'The job_tracker_github_token secret must exist in Vault';
  end if;
end;
$$;

select cron.schedule('job-tracker-dispatch', '17 */3 * * *', $job$
  do $dispatch$
  declare
    github_token text;
    response_status integer;
  begin
    select decrypted_secret into github_token
    from vault.decrypted_secrets
    where name = 'job_tracker_github_token';

    if github_token is null or github_token = '' then
      raise exception 'The job_tracker_github_token secret is missing or empty';
    end if;

    -- A synchronous request keeps the bearer out of a shared queue and reports failures to Cron.
    perform set_config('http.curlopt_timeout_msec', '15000', true);
    select response.status into response_status
    from extensions.http(row(
      'POST',
      'https://api.github.com/repos/buihunganh/job-tracker-bot/actions/workflows/run_bot.yml/dispatches',
      array[
        extensions.http_header('Authorization', 'Bearer ' || github_token),
        extensions.http_header('Accept', 'application/vnd.github+json'),
        extensions.http_header('User-Agent', 'job-tracker-bot'),
        extensions.http_header('X-GitHub-Api-Version', '2022-11-28')
      ],
      'application/json',
      '{"ref":"main"}'
    )::extensions.http_request) as response;

    if response_status is null or response_status < 200 or response_status >= 300 then
      raise exception 'GitHub workflow dispatch returned HTTP %', response_status;
    end if;
  end;
  $dispatch$;
$job$);

commit;
