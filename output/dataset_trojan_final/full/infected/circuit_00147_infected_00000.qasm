OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[2];
creg c0[1];
creg c1[1];
u(pi/2,0,pi) q[0];
u(pi/2,0,pi) q[0];
cx q[0],q[1];
mcphase(pi/4) q[0],q[1];
measure q[1] -> c1[0];
if (c1 == 1) u(0,0,pi/2) q[0];
