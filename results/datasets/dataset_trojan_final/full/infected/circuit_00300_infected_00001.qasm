OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[3];
creg c[3];
u(pi/2,0,pi) q[0];
u(0,0,pi/4) q[0];
u(pi/2,0,pi) q[0];
u(0,0,pi/2) q[0];
mcphase(pi/4) q[2],q[1];
u(pi/2,0,pi) q[2];
cx q[2],q[1];
cx q[0],q[1];
u(pi/2,0,pi) q[0];
measure q[0] -> c[0];
measure q[1] -> c[1];
measure q[2] -> c[2];
