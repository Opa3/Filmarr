/**
 * Answer to "is this service there and do the credentials work?", the same for every test of a
 * connection (`ServiceStatus` in backend/src/filmarr/integrations/base.py). Shown by
 * `TestResult` in src/lib/settings/.
 */
export interface ServiceStatus {
	ok: boolean;
	version: string | null;
	/** What the service calls itself, if it says so. */
	instance_name: string | null;
	/** Written for a person, never contains credentials. */
	message: string;
	/** `ok` is false because the service refused access, not because it was not reachable. */
	auth_failed?: boolean;
}
